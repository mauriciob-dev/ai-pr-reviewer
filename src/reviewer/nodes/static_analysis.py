"""Node 2 - static_analysis (deterministic).

Runs linters on the changed files. Their results are (a) posted as low-cost
findings and (b) passed to the LLM as context so it doesn't repeat them.
"""

from __future__ import annotations

from reviewer.deps import Deps
from reviewer.linters import run_linters
from reviewer.state import ReviewState


def static_analysis(state: ReviewState, deps: Deps) -> dict:
    return {"lint_findings": run_linters(state["files"], deps.source.repo_root)}
