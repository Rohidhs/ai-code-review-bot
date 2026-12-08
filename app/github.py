import hashlib
import hmac
from urllib.parse import quote

import httpx

API = "https://api.github.com"


def verify_signature(secret: str, body: bytes, signature_header) -> bool:
    """Check GitHub's X-Hub-Signature-256. Fails closed if no secret is configured."""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


class GitHubClient:
    def __init__(self, token: str, client: httpx.Client = None):
        self.http = client or httpx.Client(base_url=API, timeout=30)
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-code-review-bot",
        }

    def _req(self, method, path, **kw):
        headers = {**self.headers, **kw.pop("headers", {})}
        return self.http.request(method, path, headers=headers, **kw)

    def get_pr(self, owner, repo, number) -> dict:
        r = self._req("GET", f"/repos/{owner}/{repo}/pulls/{number}")
        r.raise_for_status()
        return r.json()

    def get_pr_files(self, owner, repo, number) -> list:
        files, page = [], 1
        while page <= 10:
            r = self._req("GET", f"/repos/{owner}/{repo}/pulls/{number}/files",
                          params={"per_page": 100, "page": page})
            r.raise_for_status()
            batch = r.json()
            files += batch
            if len(batch) < 100:
                break
            page += 1
        return files

    def get_file_content(self, owner, repo, path, ref):
        r = self._req("GET", f"/repos/{owner}/{repo}/contents/{quote(path)}",
                      params={"ref": ref}, headers={"Accept": "application/vnd.github.raw+json"})
        return r.text if r.status_code == 200 else None

    def list_reviews(self, owner, repo, number) -> list:
        r = self._req("GET", f"/repos/{owner}/{repo}/pulls/{number}/reviews", params={"per_page": 100})
        r.raise_for_status()
        return r.json()

    def create_review(self, owner, repo, number, commit_id, body, comments):
        """Post one review with inline comments. If GitHub rejects a line (422), fall back to a body-only review."""
        path = f"/repos/{owner}/{repo}/pulls/{number}/reviews"
        payload = {"commit_id": commit_id, "body": body, "event": "COMMENT",
                   "comments": [{"path": c["path"], "line": c["line"], "side": "RIGHT", "body": c["body"]}
                                for c in comments]}
        r = self._req("POST", path, json=payload)
        if r.status_code == 422 and comments:
            flat = body + "\n\n---\n" + "\n\n".join(
                f"**`{c['path']}:{c['line']}`**\n{c['body']}" for c in comments)
            r = self._req("POST", path, json={"commit_id": commit_id, "body": flat, "event": "COMMENT"})
        r.raise_for_status()
        return r.json()
