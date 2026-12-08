# AI Code Review Bot

Reviews GitHub pull requests automatically. For every PR it reads the diff, runs **Semgrep** for security issues, asks an **LLM** (Groq, free tier) for bugs and risks, then posts **inline comments on the exact changed lines** with a summary.

```
PR opened/updated ─► webhook (FastAPI)  or  GitHub Action
                          │
                          ▼
              fetch changed files + diffs (GitHub API)
                          │
            ┌─────────────┴─────────────┐
            ▼                           ▼
   Semgrep on changed files      LLM review of the diff
   (security findings)           (JSON: path, line, severity, fix)
            └─────────────┬─────────────┘
                          ▼
     validate every line against the diff · merge duplicates ·
     rank by severity · cap noise (max 12 comments)
                          ▼
            one GitHub review with inline comments
```

## Why it is built this way
- **Comments land on the right lines.** The diff is parsed so the LLM sees real new-file line numbers, and any comment on a line outside the diff is snapped to a nearby line or moved into the summary, so GitHub never rejects the review.
- **Low noise.** The prompt skips style nitpicks, comments are ranked by severity and capped, and lock files, images and minified files are ignored.
- **Safe by design.** Webhook signatures (HMAC-SHA256) are verified and fail closed. Diff content is treated as untrusted data in the prompt, which reduces prompt-injection risk. Semgrep problems or LLM outages never crash a review.
- **Idempotent.** A hidden marker in each review stops the same commit being reviewed twice.
- **Tested.** `pytest` covers diff parsing, webhook security, LLM-output parsing, and the whole review flow with a mocked GitHub and LLM.

## Quick start (5 minutes, dry run)
```bash
git clone https://github.com/Rohidhs/ai-code-review-bot && cd ai-code-review-bot
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install semgrep            # optional; use USE_SEMGREP=false to skip
cp .env.example .env           # Windows: copy .env.example .env  -> then fill in GITHUB_TOKEN and GROQ_API_KEY
                               # (the bot reads .env automatically)

python -m app.doctor YOUR_USER/YOUR_REPO 1   # checks your keys, repo access and PR number
python -m app.cli YOUR_USER/YOUR_REPO 1      # prints the review, posts nothing
python -m app.cli YOUR_USER/YOUR_REPO 1 --post
```
- GitHub token: Settings -> Developer settings -> Fine-grained tokens. Give it access to your repos with **Pull requests: Read and write** and **Contents: Read**.
- Groq key (free): console.groq.com -> API Keys.

## Run it automatically — pick one

### A) GitHub Action (free, no server) — recommended
1. Add the repo secret `GROQ_API_KEY`.
2. Use `.github/workflows/ai-review.yml` (this repo reviews itself) or copy `examples/use-in-other-repo.yml` into any other repo.
3. Open a PR. A review appears within about a minute. Fork PRs are skipped because GitHub hides secrets from them.

### B) Webhook server (real-time, any repo)
```bash
uvicorn app.main:app --port 8000
# expose it for local testing:  ngrok http 8000
```
GitHub repo -> Settings -> Webhooks -> Add webhook:
- Payload URL: `https://YOUR-URL/webhook`
- Content type: `application/json`
- Secret: the same value as `GITHUB_WEBHOOK_SECRET`
- Events: **Pull requests** only

Deploy with the included `Dockerfile` (Render, Fly.io, Railway, or a Hugging Face Docker Space). Note: free hosts that sleep can miss the first webhook; GitHub lets you redeliver it from the webhook page. On low-memory hosts set `USE_SEMGREP=false`.

## Configuration
See `.env.example`. Key options: `LLM_MODEL` (comma-separated fallback list; Groq retired the Llama 3.x models in Aug 2026), `USE_SEMGREP`, `SEMGREP_CONFIG`, `MAX_COMMENTS`, `MAX_PROMPT_CHARS`, `DRY_RUN`.

## Tests
```bash
pytest -q
```

## Results (first real run)
I opened a pull request containing two deliberately planted vulnerabilities and let the bot review it.

| Planted bug | Bot's finding | Severity | Placed on |
|---|---|---|---|
| `subprocess.call(cmd, shell=True)` | Command injection; pass an argument list or sanitise input | HIGH · security | the exact line, with a one-click GitHub suggestion |
| SQL built by string concatenation | SQL injection; use parameterised queries | HIGH · security | the exact line (no suggestion, because the fix spans several lines) |

![Command injection comment with a suggested change](docs/screenshots/command-injection-comment.png)
![SQL injection comment](docs/screenshots/sql-injection-comment.png)

What this does and does not show: it is one small test PR, not a benchmark, so these results say nothing about precision or recall on real code. The suggested fix for the first bug (`cmd.split()`) is a reasonable starting point but not production-safe, since it breaks on quoted arguments (`shlex.split` is better). Reviewing and correcting the bot's output is still the human's job.

## Limitations (be honest in interviews)
- It can be wrong or miss issues; it supports a human reviewer, it does not replace one.
- It sees the diff plus Semgrep results, not the whole repository, so cross-file bugs are out of reach for now.
- Very large PRs are truncated (per-file and per-request budgets).

## Roadmap
- [ ] Whole-repo context with embeddings and retrieval (RAG over the codebase)
- [ ] Learn from dismissed comments (reaction/resolve feedback)
- [ ] Evaluation set of PRs with known bugs to measure precision and recall
- [ ] GitHub App install flow instead of a personal token
- [ ] Support more static analyzers (Bandit, ESLint security rules)
