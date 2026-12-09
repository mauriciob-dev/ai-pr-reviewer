"""Where PR data comes from and where the review goes.

The graph depends on the `PRSource` protocol, not on GitHub. That lets us run
the exact same graph against a local diff (development, evals, tests).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx

from reviewer.diff_utils import build_file_change, parse_unified_diff
from reviewer.models import FileChange, PullRequest

log = logging.getLogger(__name__)

SUMMARY_MARKER = "<!-- ai-pr-reviewer:summary sha={sha} -->"
SUMMARY_MARKER_RE = re.compile(r"<!-- ai-pr-reviewer:summary sha=(\w+) -->")
FINGERPRINT_RE = re.compile(r"<!-- ai-pr-reviewer:fp=(\w+) -->")


@dataclass
class InlineComment:
    path: str
    line: int
    body: str


class PRSource(Protocol):
    repo_root: Path

    def get_pull_request(self) -> PullRequest: ...
    def list_files(self) -> list[FileChange]: ...
    def reviewed_shas(self) -> set[str]: ...
    def existing_fingerprints(self) -> set[str]: ...
    def publish_review(self, pr: PullRequest, body: str, comments: list[InlineComment]) -> str: ...


class GitHubSource:
    """Talks to the GitHub REST API. Used inside the GitHub Action."""

    def __init__(
        self,
        repo: str,
        number: int,
        token: str,
        repo_root: Path,
        api_url: str = "https://api.github.com",
    ) -> None:
        self.repo = repo
        self.number = number
        self.repo_root = repo_root
        self._client = httpx.Client(
            base_url=api_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=30,
        )

    def _paginate(self, url: str) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            resp = self._client.get(url, params={"per_page": 100, "page": page})
            resp.raise_for_status()
            batch = resp.json()
            items.extend(batch)
            if len(batch) < 100:
                return items
            page += 1

    def get_pull_request(self) -> PullRequest:
        resp = self._client.get(f"/repos/{self.repo}/pulls/{self.number}")
        resp.raise_for_status()
        data = resp.json()
        return PullRequest(
            repo=self.repo,
            number=self.number,
            title=data.get("title") or "",
            body=data.get("body") or "",
            head_sha=data["head"]["sha"],
            base_ref=data["base"]["ref"],
        )

    def list_files(self) -> list[FileChange]:
        files = []
        for item in self._paginate(f"/repos/{self.repo}/pulls/{self.number}/files"):
            files.append(
                build_file_change(
                    path=item["filename"],
                    patch=item.get("patch") or "",  # binary / huge files have no patch
                    status=item.get("status", "modified"),
                    additions=item.get("additions", 0),
                    deletions=item.get("deletions", 0),
                )
            )
        return files

    def reviewed_shas(self) -> set[str]:
        reviews = self._paginate(f"/repos/{self.repo}/pulls/{self.number}/reviews")
        return {m.group(1) for r in reviews if (m := SUMMARY_MARKER_RE.search(r.get("body") or ""))}

    def existing_fingerprints(self) -> set[str]:
        comments = self._paginate(f"/repos/{self.repo}/pulls/{self.number}/comments")
        return {m.group(1) for c in comments if (m := FINGERPRINT_RE.search(c.get("body") or ""))}

    def publish_review(self, pr: PullRequest, body: str, comments: list[InlineComment]) -> str:
        url = f"/repos/{self.repo}/pulls/{self.number}/reviews"
        payload = {
            "commit_id": pr.head_sha,
            "body": body,
            "event": "COMMENT",
            "comments": [
                {"path": c.path, "line": c.line, "side": "RIGHT", "body": c.body} for c in comments
            ],
        }
        resp = self._client.post(url, json=payload)
        if resp.status_code == 422 and comments:
            # One invalid line makes GitHub reject the whole review. Degrade
            # gracefully: move every comment into the summary body.
            log.warning("GitHub rejected inline comments (%s); falling back", resp.text[:200])
            fallback = (
                body
                + "\n\n---\n\n"
                + "\n\n".join(f"**`{c.path}:{c.line}`**\n\n{c.body}" for c in comments)
            )
            resp = self._client.post(url, json={**payload, "body": fallback, "comments": []})
        resp.raise_for_status()
        return resp.json().get("html_url", "")


@dataclass
class LocalSource:
    """Reads a unified diff from disk; 'publishes' into memory. For dev and evals."""

    diff_path: Path
    repo_root: Path
    title: str = "Local review"
    published: dict = field(default_factory=dict)

    def get_pull_request(self) -> PullRequest:
        return PullRequest(repo="local/repo", number=0, title=self.title, head_sha="local")

    def list_files(self) -> list[FileChange]:
        return parse_unified_diff(self.diff_path.read_text())

    def reviewed_shas(self) -> set[str]:
        return set()

    def existing_fingerprints(self) -> set[str]:
        return set()

    def publish_review(self, pr: PullRequest, body: str, comments: list[InlineComment]) -> str:
        self.published = {"body": body, "comments": comments}
        return f"local://{self.diff_path}"
