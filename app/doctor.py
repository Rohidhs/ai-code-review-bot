"""Setup checker:  python -m app.doctor owner/repo 1
Tells you exactly what is wrong (token, repo access, PR number, Groq key) in plain words."""
import sys

import httpx

from .config import get_settings
from .github import GitHubClient


def diagnose(settings, full_name: str, number: int, http: httpx.Client = None, groq_http: httpx.Client = None) -> list:
    out = []
    tok = settings.github_token
    if not tok:
        return ["X GITHUB_TOKEN is empty. Open the .env file, paste your token after GITHUB_TOKEN=, save, and run again."]
    if tok.endswith("xxx"):
        return ["X GITHUB_TOKEN in .env is still the placeholder. Replace it with your real token and save the file."]
    out.append(f"OK token loaded ({len(tok)} characters)")
    gh = GitHubClient(tok, http)
    owner_repo = full_name.strip().strip("/")

    r = gh._req("GET", "/user")
    if r.status_code == 401:
        return out + ["X GitHub says the token is invalid or expired. Create a new fine-grained token and paste it into .env."]
    if r.status_code == 200:
        out.append(f"OK token belongs to GitHub user: {r.json().get('login')}")

    r = gh._req("GET", f"/repos/{owner_repo}")
    if r.status_code == 404:
        return out + [f"X Cannot see repo '{owner_repo}'. Either the name is misspelled, or the repo is private and your token "
                      "was not given access to it. Fix: GitHub -> Settings -> Developer settings -> Fine-grained tokens -> "
                      "your token -> Edit -> Repository access -> add this repo (Pull requests: Read and write, Contents: Read)."]
    if r.status_code != 200:
        return out + [f"X GitHub returned {r.status_code} for the repo."]
    out.append(f"OK repo found ({'private' if r.json().get('private') else 'public'})")

    r = gh._req("GET", f"/repos/{owner_repo}/pulls/{number}")
    if r.status_code == 404:
        lst = gh._req("GET", f"/repos/{owner_repo}/pulls", params={"state": "all", "per_page": 10})
        nums = [p["number"] for p in lst.json()] if lst.status_code == 200 else []
        hint = f" Pull requests that exist: {nums}." if nums else " This repo has no pull requests yet; create one first."
        return out + [f"X Pull request #{number} not found.{hint}"]
    out.append(f"OK pull request #{number} found: {r.json().get('title')!r}")

    perm = (r.json().get("base", {}).get("repo", {}).get("permissions") or {})
    if perm and not (perm.get("push") or perm.get("pull")):
        out.append("! Token may lack write access; posting a review needs Pull requests: Read and write.")
    out += check_groq(settings, groq_http)
    if not any(line.startswith("X") for line in out):
        out.append("All checks passed. Now run:  python -m app.cli " + f"{owner_repo} {number}")
    return out


def check_groq(settings, http=None) -> list:
    if not settings.groq_api_key:
        return ["X GROQ_API_KEY is empty. Add it to .env (free key from console.groq.com)."]
    http = http or httpx.Client(timeout=20)
    try:
        r = http.get("https://api.groq.com/openai/v1/models",
                     headers={"Authorization": f"Bearer {settings.groq_api_key}"})
    except httpx.HTTPError:
        return ["! Could not reach Groq to verify the key and model (network problem?)."]
    if r.status_code in (401, 403):
        return ["X Groq rejected the key. Create a new one at console.groq.com and paste it into .env."]
    if r.status_code != 200:
        return [f"! Groq returned {r.status_code} while listing models."]
    ids = [m["id"] for m in r.json().get("data", [])]
    wanted = [m.strip() for m in settings.llm_model.split(",") if m.strip()]
    ok = [m for m in wanted if m in ids]
    if ok:
        return [f"OK GROQ_API_KEY works; model available: {ok[0]}"]
    skip = ("whisper", "tts", "guard", "orpheus", "embed")
    chat = [i for i in ids if not any(k in i for k in skip)]
    return [f"X None of your models {wanted} exist on Groq now. Set LLM_MODEL in .env to one of: {', '.join(chat[:8])}"]


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python -m app.doctor owner/repo PR_NUMBER")
    print("\n".join(diagnose(get_settings(), sys.argv[1], int(sys.argv[2]))))
