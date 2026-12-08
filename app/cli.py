"""Review a PR from the terminal (or from a GitHub Action).

  python -m app.cli owner/repo 12            # dry run: prints the review
  python -m app.cli owner/repo 12 --post     # posts it to GitHub
"""
import argparse
import logging
import sys
from dataclasses import replace

import httpx

from .config import get_settings
from .github import GitHubClient
from .reviewer import review_pull_request


def main(argv=None):
    ap = argparse.ArgumentParser(description="AI code review for one pull request")
    ap.add_argument("repo", help="owner/name")
    ap.add_argument("number", type=int)
    ap.add_argument("--post", action="store_true", help="post the review (default: dry run)")
    ap.add_argument("--force", action="store_true", help="review even if this commit was already reviewed")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    owner, repo = args.repo.split("/")
    settings = replace(get_settings(), dry_run=not args.post)
    try:
        result = review_pull_request(GitHubClient(settings.github_token), settings, owner, repo, args.number,
                                     force=args.force)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        print(f"\nGitHub error {code}. Run this to see exactly what is wrong:\n"
              f"    python -m app.doctor {args.repo} {args.number}")
        sys.exit(1)
    if result.skipped_reason:
        print(f"Skipped: {result.skipped_reason}")
        return
    print(result.summary)
    for c in result.comments:
        print(f"\n--- {c['path']}:{c['line']} ---\n{c['body']}")
    print("\nPosted to GitHub." if result.posted else "\n(dry run: nothing posted. Use --post to publish.)")


if __name__ == "__main__":
    main()
