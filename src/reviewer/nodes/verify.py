"""Node 6 - verify (LLM-as-judge / reflection).

A second, skeptical pass over the candidate findings, batched in ONE call.
The reviewer agent optimises for finding problems; the verifier optimises for
rejecting false positives. False positives are what make developers ignore
an AI reviewer, so this step is where precision comes from.

Finally applies the confidence threshold.
"""

from __future__ import annotations

import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from reviewer.deps import Deps
from reviewer.llm import structured
from reviewer.models import Finding, VerificationResult
from reviewer.prompts import VERIFY_SYSTEM
from reviewer.state import ReviewState

log = logging.getLogger(__name__)
CONTEXT_LINES = 6


def _snippet(deps: Deps, f: Finding) -> str:
    try:
        lines = (deps.source.repo_root / f.path).read_text(errors="replace").splitlines()
    except OSError:
        return "(file not available)"
    start, end = max(f.line - CONTEXT_LINES, 1), min(f.line + CONTEXT_LINES, len(lines))
    return "\n".join(f"{i:>4} {lines[i - 1]}" for i in range(start, end + 1))


def verify(state: ReviewState, deps: Deps, config: RunnableConfig | None = None) -> dict:
    inline = state.get("final_findings", [])
    general = state.get("general_findings", [])
    candidates = inline + general
    threshold = deps.settings.min_confidence
    if not candidates:
        return {}

    payload = [
        {
            "id": i,
            "path": f.path,
            "line": f.line,
            "severity": f.severity.value,
            "category": f.category.value,
            "title": f.title,
            "message": f.message,
            "suggestion": f.suggestion,
            "code": _snippet(deps, f),
        }
        for i, f in enumerate(candidates)
    ]
    messages = [
        SystemMessage(VERIFY_SYSTEM),
        HumanMessage("Findings to verify:\n" + json.dumps(payload, indent=2)),
    ]
    try:
        result: VerificationResult = structured(deps.llm, VerificationResult).invoke(
            messages, config
        )
        verdicts = {v.id: v for v in result.verdicts}
    except Exception as exc:  # noqa: BLE001 - fail open: keep findings, report the error
        log.warning("Verification failed, keeping unverified findings: %s", exc)
        return {
            "final_findings": [f for f in inline if f.confidence >= threshold],
            "general_findings": [f for f in general if f.confidence >= threshold],
            "errors": [f"verify: {type(exc).__name__}: {exc}"],
        }

    def judge(index: int, f: Finding) -> Finding | None:
        v = verdicts.get(index)
        if v is not None and not v.keep:
            return None
        if v is not None and v.severity is not None:
            f = f.model_copy(update={"severity": v.severity})
        return f if f.confidence >= threshold else None

    kept_inline = [k for i, f in enumerate(inline) if (k := judge(i, f))]
    kept_general = [k for i, f in enumerate(general, start=len(inline)) if (k := judge(i, f))]
    log.info("Verifier kept %d/%d findings", len(kept_inline) + len(kept_general), len(candidates))
    return {"final_findings": kept_inline, "general_findings": kept_general}
