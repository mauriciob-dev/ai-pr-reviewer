"""Node 1 - fetch_pr (deterministic).

Loads PR metadata and changed files, filters out what is not worth reviewing,
and applies hard size limits. It also makes the run idempotent: if this exact
commit was already reviewed, it returns no files and the graph ends.
"""

from __future__ import annotations

import logging

from reviewer.deps import Deps
from reviewer.diff_utils import is_ignored
from reviewer.state import ReviewState

log = logging.getLogger(__name__)


def fetch_pr(state: ReviewState, deps: Deps) -> dict:
    s = deps.settings
    pr = deps.source.get_pull_request()

    if pr.head_sha and pr.head_sha in deps.source.reviewed_shas():
        log.info("Commit %s already reviewed, nothing to do", pr.head_sha)
        return {"pr": pr, "files": [], "skipped_files": ["(commit already reviewed)"]}

    reviewable, skipped = [], []
    for f in deps.source.list_files():
        if f.status == "removed" or not f.patch or not f.added_lines:
            skipped.append(f"{f.path} (no added lines)")
        elif is_ignored(f.path, s.ignore_patterns):
            skipped.append(f"{f.path} (ignored pattern)")
        else:
            if len(f.patch) > s.max_patch_chars:
                f.patch = f.patch[: s.max_patch_chars] + "\n... [diff truncated]"
            reviewable.append(f)

    # Biggest changes first; beyond max_files we skip instead of blowing the budget.
    reviewable.sort(key=lambda f: f.additions, reverse=True)
    for f in reviewable[s.max_files :]:
        skipped.append(f"{f.path} (over max_files={s.max_files})")

    files = reviewable[: s.max_files]
    log.info("Reviewing %d files, skipped %d", len(files), len(skipped))
    return {"pr": pr, "files": files, "skipped_files": skipped}
