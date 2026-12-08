import json

import httpx

from app.config import Settings
from app.github import GitHubClient
from app.reviewer import ReviewResult, review_pull_request

PATCH = """@@ -1,3 +1,6 @@
 import os
+import subprocess
 
+def run(cmd):
+    return subprocess.call(cmd, shell=True)
 print("x")"""


def make_gh(reviews=None, post_status=200, log=None):
    log = log if log is not None else []

    def handler(req: httpx.Request):
        p = req.url.path
        log.append((req.method, p, req.content))
        if req.method == "GET" and p.endswith("/pulls/7"):
            return httpx.Response(200, json={"head": {"sha": "abc123"}, "title": "Add runner", "body": ""})
        if p.endswith("/pulls/7/files"):
            return httpx.Response(200, json=[
                {"filename": "app.py", "status": "modified", "patch": PATCH},
                {"filename": "package-lock.json", "status": "modified", "patch": "@@ -1 +1 @@\n+x"},
                {"filename": "logo.png", "status": "added"}])
        if p.endswith("/pulls/7/reviews") and req.method == "GET":
            return httpx.Response(200, json=reviews or [])
        if p.endswith("/pulls/7/reviews") and req.method == "POST":
            return httpx.Response(post_status, json={"id": 1})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    return GitHubClient("tok", client), log


def fake_llm(settings, system, user, **kw):
    assert "package-lock.json" not in user and "logo.png" not in user      # skipped files never reach the LLM
    assert "5 +     return subprocess.call" in user.replace("\n", " ") or "return subprocess.call" in user
    return json.dumps({"summary": "Adds a shell runner.", "comments": [
        {"path": "app.py", "line": 5, "severity": "high", "category": "security",
         "body": "shell=True allows command injection.", "suggestion": "    return subprocess.call(cmd)"},
        {"path": "app.py", "line": 99, "severity": "low", "category": "bug", "body": "far outside the diff"},
        {"path": "ghost.py", "line": 1, "severity": "high", "category": "bug", "body": "unknown file"}]})


SETTINGS = Settings(use_semgrep=False, groq_api_key="x")


def test_posts_validated_review():
    gh, log = make_gh()
    res = review_pull_request(gh, SETTINGS, "me", "proj", 7, llm=fake_llm)
    assert res.posted and len(res.comments) == 1
    posts = [c for c in log if c[0] == "POST"]
    assert len(posts) == 1
    payload = json.loads(posts[0][2])
    assert payload["commit_id"] == "abc123" and payload["event"] == "COMMENT"
    inline = payload["comments"]
    assert inline == [{"path": "app.py", "line": 5, "side": "RIGHT", "body": inline[0]["body"]}]
    assert "HIGH · security" in inline[0]["body"] and "```suggestion" in inline[0]["body"]
    assert "<!-- ai-code-review:abc123 -->" in payload["body"]
    assert "app.py:99" in payload["body"]          # off-diff note kept in the summary
    assert "ghost.py:1" not in payload["body"]     # unknown file dropped


def test_skips_already_reviewed_commit():
    gh, log = make_gh(reviews=[{"body": "x <!-- ai-code-review:abc123 -->"}])
    res = review_pull_request(gh, SETTINGS, "me", "proj", 7, llm=fake_llm)
    assert "already reviewed" in res.skipped_reason
    assert not [c for c in log if c[0] == "POST"]


def test_dry_run_posts_nothing():
    gh, log = make_gh()
    s = Settings(use_semgrep=False, dry_run=True)
    res = review_pull_request(gh, s, "me", "proj", 7, llm=fake_llm)
    assert not res.posted and res.comments and not [c for c in log if c[0] == "POST"]


def test_llm_outage_is_handled():
    gh, _ = make_gh()
    def boom(*a, **k): raise RuntimeError("down")
    res = review_pull_request(gh, SETTINGS, "me", "proj", 7, llm=boom)
    assert isinstance(res, ReviewResult) and "LLM unavailable" in res.skipped_reason


def test_422_falls_back_to_body_only_review():
    gh, log = make_gh(post_status=422)
    # first POST 422 -> second POST also 422 in this mock -> raises; verify the fallback was attempted
    try:
        review_pull_request(gh, SETTINGS, "me", "proj", 7, llm=fake_llm)
    except httpx.HTTPStatusError:
        pass
    posts = [json.loads(c[2]) for c in log if c[0] == "POST"]
    assert len(posts) == 2 and "comments" not in posts[1] and "app.py:5" in posts[1]["body"]
