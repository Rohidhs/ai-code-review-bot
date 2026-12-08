"""Orchestrates one review: fetch diff -> (semgrep) -> LLM -> validate lines -> post."""
import logging
from dataclasses import dataclass, field

from .diff import nearest_line, parse_patch
from .llm import SYSTEM_PROMPT, build_user_prompt, call_llm, parse_review_json
from .semgrep_runner import run_semgrep

log = logging.getLogger("review")
MARKER = "<!-- ai-code-review:{sha} -->"
RANK = {"high": 3, "medium": 2, "low": 1}
SKIP_SUFFIX = (".lock", ".min.js", ".min.css", ".map", ".png", ".jpg", ".jpeg", ".gif", ".svg",
               ".ico", ".pdf", ".woff", ".woff2", ".zip", ".gz", ".pyc", ".snap")
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock"}
MAX_FILE_CHARS = 9000
MAX_LLM_CALLS = 4


@dataclass
class ReviewResult:
    summary: str = ""
    comments: list = field(default_factory=list)
    posted: bool = False
    skipped_reason: str = ""


def should_review(f: dict) -> bool:
    name = f.get("filename", "")
    return (f.get("status") != "removed" and bool(f.get("patch"))
            and name.split("/")[-1] not in SKIP_NAMES and not name.lower().endswith(SKIP_SUFFIX))


def chunk_files(items, max_chars):
    """items: [(path, annotated_text)] -> list of chunks that each fit the prompt budget."""
    chunks, cur, size = [], [], 0
    for path, text in items:
        if len(text) > MAX_FILE_CHARS:
            text = text[:MAX_FILE_CHARS] + "\n[diff truncated]"
        if cur and size + len(text) > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append((path, text))
        size += len(text)
    if cur:
        chunks.append(cur)
    return chunks[:MAX_LLM_CALLS]


def _format_body(c, parsed):
    body = f"**{c['severity'].upper()} · {c['category']}**\n\n{c['body']}"
    sug = (c.get("suggestion") or "").rstrip("\n")
    one_line = "\n" not in sug and ";" not in sug.strip().rstrip(";")   # no multi-line / joined statements
    if sug and one_line and c["line"] in parsed[c["path"]].added:
        body += f"\n\n```suggestion\n{sug}\n```"
    return body


def review_pull_request(gh, settings, owner, repo, number, head_sha=None, llm=None, force=False) -> ReviewResult:
    llm = llm or call_llm
    pr = gh.get_pr(owner, repo, number)
    sha = head_sha or pr["head"]["sha"]
    marker = MARKER.format(sha=sha)

    if not force and any(marker in (rv.get("body") or "") for rv in gh.list_reviews(owner, repo, number)):
        return ReviewResult(skipped_reason="this commit was already reviewed")

    parsed = {f["filename"]: parse_patch(f["patch"])
              for f in gh.get_pr_files(owner, repo, number) if should_review(f)}
    if not parsed:
        return ReviewResult(skipped_reason="no reviewable changes")

    # 1) static analysis on the changed files (optional)
    findings = []
    if settings.use_semgrep:
        contents = {}
        for path, pp in list(parsed.items())[:25]:
            text = gh.get_file_content(owner, repo, path, sha)
            if text and len(text) < 200_000:
                contents[path] = text
        findings = [f for f in run_semgrep(contents, settings.semgrep_config)
                    if f.path in parsed and f.line in parsed[f.path].added]

    # 2) LLM review in chunks
    raw_comments, summaries, llm_ok = [], [], False
    items = [(p, pp.annotated) for p, pp in parsed.items()]
    for chunk in chunk_files(items, settings.max_prompt_chars):
        paths = {p for p, _ in chunk}
        hints = [f for f in findings if f.path in paths]
        try:
            data = parse_review_json(llm(settings, SYSTEM_PROMPT,
                                         build_user_prompt(pr.get("title"), pr.get("body"), chunk, hints)))
            llm_ok = True
            raw_comments += data["comments"]
            if data["summary"]:
                summaries.append(data["summary"])
        except Exception as exc:
            log.warning("LLM call failed: %s", exc)
    if not llm_ok and not findings:
        return ReviewResult(skipped_reason="LLM unavailable and no static findings")

    # 3) semgrep findings become comments too, so real security hits never get lost
    for f in findings:
        raw_comments.append({"path": f.path, "line": f.line, "severity": f.severity, "category": "security",
                             "body": f"Semgrep `{f.rule}`: {f.message}"})

    # 4) validate lines, normalise, merge duplicates per (path, line)
    merged, leftover = {}, []
    for c in raw_comments:
        path = c.get("path")
        try:
            line = int(c.get("line"))
        except (TypeError, ValueError):
            continue
        if path not in parsed or not str(c.get("body", "")).strip():
            continue
        valid = parsed[path].commentable
        if line not in valid:
            snapped = nearest_line(valid, line)
            if snapped is None:
                leftover.append(f"`{path}:{line}` {str(c['body']).strip()}")
                continue
            line = snapped
        sev = str(c.get("severity", "low")).lower()
        item = {"path": path, "line": line, "severity": sev if sev in RANK else "low",
                "category": str(c.get("category") or "maintainability").lower(),
                "body": str(c["body"]).strip(), "suggestion": c.get("suggestion") or ""}
        key = (path, line)
        if key in merged:
            old = merged[key]
            old["body"] += "\n\n---\n\n" + item["body"]
            old["suggestion"] = old["suggestion"] or item["suggestion"]
            if RANK[item["severity"]] > RANK[old["severity"]]:
                old["severity"] = item["severity"]
        else:
            merged[key] = item

    ordered = sorted(merged.values(), key=lambda c: (-RANK[c["severity"]], c["path"], c["line"]))
    kept, overflow = ordered[:settings.max_comments], max(0, len(ordered) - settings.max_comments)
    for c in kept:
        c["body"] = _format_body(c, parsed)

    # 5) summary
    counts = {s: sum(1 for c in kept if c["severity"] == s) for s in RANK}
    lines = ["## 🤖 AI Code Review", "", " ".join(summaries).strip() or "Automated review of this pull request.", ""]
    if kept:
        lines.append(f"**{len(kept)} inline comment(s)** — {counts['high']} high, {counts['medium']} medium, {counts['low']} low"
                     + (f" (+{overflow} lower-priority not shown)" if overflow else ""))
    else:
        lines.append("✅ No significant issues found.")
    if leftover:
        lines += ["", "**Notes on lines outside the diff:**"] + [f"- {x}" for x in leftover[:5]]
    lines += ["", f"<sub>Automated review by ai-code-review-bot · model `{settings.llm_model.split(',')[0]}`. "
                  "It can be wrong, so use your judgment.</sub>", marker]
    summary = "\n".join(lines)

    result = ReviewResult(summary=summary, comments=kept)
    if not settings.dry_run:
        gh.create_review(owner, repo, number, sha, summary, kept)
        result.posted = True
    return result
