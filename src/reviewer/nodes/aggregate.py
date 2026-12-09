"""Node 5 - aggregate (deterministic fan-in).

Runs once after every review_file branch finished. Thanks to the
operator.add reducer, state["findings"] already holds all branches' results.

1. Deduplicate (same file, line and category -> keep the most confident).
2. Validate the line against the diff. GitHub rejects comments on lines
   outside the hunk, so we snap to the nearest added line (<= 3 lines away)
   or move the finding to the general section of the summary.
"""

from __future__ import annotations

from reviewer.deps import Deps
from reviewer.models import FileChange, Finding
from reviewer.state import ReviewState

SNAP_DISTANCE = 3


def dedupe(findings: list[Finding]) -> list[Finding]:
    best: dict[tuple, Finding] = {}
    for f in findings:
        key = (f.path, f.line, f.category)
        if key not in best or f.confidence > best[key].confidence:
            best[key] = f
    return list(best.values())


def place_on_diff(
    findings: list[Finding], files: list[FileChange]
) -> tuple[list[Finding], list[Finding]]:
    by_path = {f.path: f for f in files}
    inline, general = [], []
    for f in findings:
        file = by_path.get(f.path)
        if file is None:
            continue  # hallucinated path
        if f.line in file.commentable_lines:
            inline.append(f)
            continue
        nearest = min(file.added_lines, key=lambda ln: abs(ln - f.line), default=None)
        if nearest is not None and abs(nearest - f.line) <= SNAP_DISTANCE:
            inline.append(f.model_copy(update={"line": nearest}))
        else:
            general.append(f)
    return inline, general


def aggregate(state: ReviewState, deps: Deps) -> dict:
    inline, general = place_on_diff(dedupe(state.get("findings", [])), state["files"])
    return {"final_findings": inline, "general_findings": general}
