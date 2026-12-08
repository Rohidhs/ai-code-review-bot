"""Optional static analysis. If semgrep isn't installed the bot still works (LLM-only)."""
import json
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

log = logging.getLogger("review.semgrep")
SEVERITY = {"ERROR": "high", "WARNING": "medium", "INFO": "low"}


@dataclass
class Finding:
    path: str
    line: int
    severity: str
    rule: str
    message: str


def run_semgrep(files: dict, config: str, timeout: int = 90) -> list:
    """files: {relative_path: content}. Returns findings; never raises."""
    if not files or not shutil.which("semgrep"):
        return []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for rel, content in files.items():
                norm = os.path.normpath(rel)
                if os.path.isabs(norm) or norm.startswith(".."):
                    continue
                dest = os.path.join(tmp, norm)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "w", encoding="utf-8") as fh:
                    fh.write(content)
            proc = subprocess.run(
                ["semgrep", "--config", config, "--json", "--quiet", "--metrics=off", "--disable-version-check", tmp],
                capture_output=True, text=True, timeout=timeout,
                env={**os.environ, "SEMGREP_ENABLE_VERSION_CHECK": "0", "SEMGREP_SEND_METRICS": "off"})
            data = json.loads(proc.stdout or "{}")
            out = []
            for r in data.get("results", []):
                extra = r.get("extra", {})
                out.append(Finding(
                    path=os.path.relpath(r["path"], tmp).replace(os.sep, "/"),
                    line=int(r["start"]["line"]),
                    severity=SEVERITY.get(str(extra.get("severity", "INFO")).upper(), "low"),
                    rule=r.get("check_id", "semgrep").split(".")[-1],
                    message=extra.get("message", "").strip()))
            return out
    except Exception as exc:  # semgrep problems must never block a review
        log.warning("semgrep failed: %s", exc)
        return []
