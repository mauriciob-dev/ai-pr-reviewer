"""CLI entrypoint.

GitHub Action:   python -m reviewer github
Local diff:      python -m reviewer local --diff changes.diff --repo . [--title "..."]
Add --dry-run to print the review instead of publishing it.
Graph diagram:   python -m reviewer graph   (Mermaid, generated from the compiled graph)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from reviewer.config import Settings, load_dotenv
from reviewer.deps import Deps
from reviewer.graph import draw_mermaid, run_review
from reviewer.llm import default_llm
from reviewer.sources import GitHubSource, InlineComment, LocalSource


class DryRun:
    """Wraps any source and prints the review instead of publishing it."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def publish_review(self, pr, body: str, comments: list[InlineComment]) -> str:
        print("=" * 80 + "\n" + body + "\n" + "=" * 80)
        for c in comments:
            print(f"\n--- {c.path}:{c.line} ---\n{c.body}")
        return "dry-run"


def github_source_from_env() -> GitHubSource:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    number = event.get("pull_request", {}).get("number") or event.get("number")
    if not number:
        sys.exit("This event has no pull request (use on: pull_request)")
    return GitHubSource(
        repo=os.environ["GITHUB_REPOSITORY"],
        number=int(number),
        token=os.environ["GITHUB_TOKEN"],
        repo_root=Path(os.getenv("GITHUB_WORKSPACE", ".")),
        api_url=os.getenv("GITHUB_API_URL", "https://api.github.com"),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-pr-reviewer")
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("github", help="Review the PR of the current GitHub Actions event")
    local = sub.add_parser("local", help="Review a unified diff file")
    local.add_argument("--diff", type=Path, required=True)
    local.add_argument("--repo", type=Path, default=Path("."))
    local.add_argument("--title", default="Local review")
    for p in sub.choices.values():
        p.add_argument("--dry-run", action="store_true")
    sub.add_parser("graph", help="Print the LangGraph diagram as Mermaid")
    args = parser.parse_args(argv)
    load_dotenv()

    if args.mode == "graph":
        print(draw_mermaid())
        return 0

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s: %(message)s"
    )

    source = (
        github_source_from_env()
        if args.mode == "github"
        else LocalSource(diff_path=args.diff, repo_root=args.repo, title=args.title)
    )
    if args.dry_run or args.mode == "local":
        source = DryRun(source)

    settings = Settings()
    deps = Deps(source=source, llm=default_llm(settings.model), settings=settings)
    result = run_review(deps)

    print(
        f"\nReview: {result.get('review_url', 'skipped')} · {deps.usage_summary().describe()}"
        f" · {deps.elapsed_seconds():.1f}s"
    )
    return int(result.get("exit_code", 0))


if __name__ == "__main__":
    sys.exit(main())
