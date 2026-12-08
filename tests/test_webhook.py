import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app import main

SECRET = "s3cret"


def sign(body: bytes, secret=SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def post(client, payload, event="pull_request", secret=SECRET):
    body = json.dumps(payload).encode()
    return client.post("/webhook", content=body,
                       headers={"X-Hub-Signature-256": sign(body, secret), "X-GitHub-Event": event,
                                "Content-Type": "application/json"})


def pr_payload(action="opened", draft=False):
    return {"action": action, "repository": {"full_name": "me/proj"},
            "pull_request": {"number": 7, "draft": draft, "head": {"sha": "abc123"}}}


def setup(monkeypatch):
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", SECRET)
    calls = []
    monkeypatch.setattr(main, "run_review", lambda *a: calls.append(a))
    return TestClient(main.app), calls


def test_rejects_bad_signature(monkeypatch):
    client, calls = setup(monkeypatch)
    assert post(client, pr_payload(), secret="wrong").status_code == 401
    assert calls == []


def test_fails_closed_without_secret(monkeypatch):
    monkeypatch.delenv("GITHUB_WEBHOOK_SECRET", raising=False)
    client = TestClient(main.app)
    assert post(client, pr_payload()).status_code == 401


def test_ping(monkeypatch):
    client, _ = setup(monkeypatch)
    assert post(client, {"zen": "hi"}, event="ping").json() == {"msg": "pong"}


def test_pr_opened_is_queued(monkeypatch):
    client, calls = setup(monkeypatch)
    r = post(client, pr_payload())
    assert r.status_code == 202
    assert calls == [("me", "proj", 7, "abc123")]


def test_ignores_drafts_closed_and_other_events(monkeypatch):
    client, calls = setup(monkeypatch)
    assert "ignored" in post(client, pr_payload(draft=True)).json()
    assert "ignored" in post(client, pr_payload(action="closed")).json()
    assert "ignored" in post(client, {"x": 1}, event="push").json()
    assert calls == []
