"""Node 3 - plan_review (LLM, structured output).

One cheap call that sees only file names, sizes and the first lines of each
diff, and decides which files deserve a deep review and what to focus on.
This is the "router" that saves tokens on trivial files.
"""

from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from reviewer.deps import Deps
from reviewer.llm import structured
from reviewer.models import Category, FilePlan, ReviewPlan
from reviewer.prompts import PLAN_SYSTEM
from reviewer.state import ReviewState

log = logging.getLogger(__name__)

DEFAULT_FOCUS = [Category.security, Category.bug, Category.performance]


def plan_review(state: ReviewState, deps: Deps, config: RunnableConfig | None = None) -> dict:
    files = state["files"]
    pr = state["pr"]
    summary = "\n\n".join(
        f"- {f.path} ({f.status}, +{f.additions}/-{f.deletions})\n"
        + "\n".join(f.patch.splitlines()[:15])
        for f in files
    )
    messages = [
        SystemMessage(PLAN_SYSTEM),
        HumanMessage(f"PR title: {pr.title}\n\nChanged files:\n{summary}"),
    ]

    planned: dict[str, FilePlan] = {}
    try:
        result: ReviewPlan = structured(deps.llm, ReviewPlan).invoke(messages, config)
        planned = {p.path: p for p in result.files}
    except Exception as exc:  # noqa: BLE001 - planning is an optimisation, never a blocker
        log.warning("Planning failed, reviewing every file: %s", exc)

    # Any file the LLM forgot (or a failed call) falls back to a full review.
    plan = [
        planned.get(f.path)
        or FilePlan(path=f.path, skip=False, focus=DEFAULT_FOCUS, reason="default")
        for f in files
    ]
    for p in plan:
        if not p.skip and not p.focus:
            p.focus = DEFAULT_FOCUS
    return {"plan": plan}
