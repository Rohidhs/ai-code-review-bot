import json
import logging

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .config import get_settings
from .github import GitHubClient, verify_signature
from .reviewer import review_pull_request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("webhook")
app = FastAPI(title="AI Code Review Bot")
HANDLED = {"opened", "synchronize", "reopened", "ready_for_review"}


def run_review(owner, repo, number, sha):
    """Runs in the background so the webhook can answer GitHub within its 10s limit."""
    settings = get_settings()
    try:
        result = review_pull_request(GitHubClient(settings.github_token), settings, owner, repo, number, sha)
        log.info("%s/%s#%s -> %s", owner, repo, number,
                 result.skipped_reason or f"posted={result.posted}, comments={len(result.comments)}")
    except Exception:
        log.exception("review failed for %s/%s#%s", owner, repo, number)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/webhook")
async def webhook(request: Request, background: BackgroundTasks,
                  x_hub_signature_256: str = Header(None), x_github_event: str = Header(None)):
    body = await request.body()
    if not verify_signature(get_settings().webhook_secret, body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="invalid signature")
    if x_github_event == "ping":
        return {"msg": "pong"}
    if x_github_event != "pull_request":
        return {"ignored": x_github_event}
    payload = json.loads(body)
    pr = payload.get("pull_request", {})
    if payload.get("action") not in HANDLED or pr.get("draft"):
        return {"ignored": f"action={payload.get('action')} draft={pr.get('draft')}"}
    owner, repo = payload["repository"]["full_name"].split("/")
    background.add_task(run_review, owner, repo, pr["number"], pr["head"]["sha"])
    return JSONResponse({"status": "queued"}, status_code=202)
