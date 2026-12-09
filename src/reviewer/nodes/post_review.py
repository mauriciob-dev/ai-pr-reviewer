"""Node 7 - post_review (deterministic, side effect).

Merges LLM and linter findings, drops anything already posted on a previous
push (fingerprints), caps the number of comments, renders markdown and
publishes ONE review. Also computes the exit code used to gate CI.
"""

from __future__ import annotations

from reviewer.deps import Deps
from reviewer.models import Finding, Severity
from reviewer.sources import SUMMARY_MARKER, InlineComment
from reviewer.state import ReviewState

ICONS = {"critical": "🛑", "high": "🔴", "medium": "🟠", "low": "🟡"}


def render_comment(f: Finding) -> str:
    parts = [
        f"**{ICONS[f.severity.value]} {f.severity.value.capitalize()} · {f.category.value}**"
        f" - {f.title}",
        "",
        f.message,
    ]
    if f.suggestion:
        parts += ["", "**Suggestion**", "", f.suggestion]
    origin = "linter" if f.source == "linter" else f"confidence {f.confidence:.2f}"
    parts += [
        "",
        f"<sub>{origin} · ai-pr-reviewer</sub>",
        f"<!-- ai-pr-reviewer:fp={f.fingerprint} -->",
    ]
    return "\n".join(parts)


def render_summary(state: ReviewState, inline: list[Finding], deps: Deps) -> str:
    pr = state["pr"]
    general = state.get("general_findings", [])
    all_f = inline + general
    counts = {s.value: sum(1 for f in all_f if f.severity == s) for s in Severity}
    lines = [
        SUMMARY_MARKER.format(sha=pr.head_sha),
        "## 🤖 AI Code Review",
        "",
    ]
    if not all_f:
        lines.append("No issues found in the reviewed changes. ✅")
    else:
        badge = " · ".join(f"{ICONS[k]} {v} {k}" for k, v in reversed(counts.items()) if v)
        lines += [
            f"**{len(all_f)} finding{'s' if len(all_f) != 1 else ''}** - {badge}",
            "",
            "| Severity | Location | Issue |",
            "|---|---|---|",
        ]
        for f in sorted(all_f, key=lambda x: -x.severity.rank):
            lines.append(
                f"| {ICONS[f.severity.value]} {f.severity.value} | "
                f"`{f.path}:{f.line}` | {f.title} |"
            )
    if general:
        lines += ["", "### Findings outside the diff", ""]
        lines += [f"**`{f.path}:{f.line}`** - {f.title}\n\n{f.message}\n" for f in general]
    if state.get("skipped_files"):
        lines += ["", "<details><summary>Skipped files</summary>", ""]
        lines += [f"- {s}" for s in state["skipped_files"]]
        lines += ["", "</details>"]
    if state.get("errors"):
        lines += ["", "⚠️ **Partial review** - some steps failed:", ""]
        lines += [f"- `{e[:200]}`" for e in state["errors"]]
    reviewed = len(state.get("files", []))
    lines += [
        "",
        f"<sub>{reviewed} file{'s' if reviewed != 1 else ''} reviewed · "
        f"model `{deps.settings.model}` · {deps.total_tokens():,} tokens</sub>",
    ]
    return "\n".join(lines)


def select_findings(state: ReviewState, deps: Deps) -> list[Finding]:
    s = deps.settings
    findings = list(state.get("final_findings", []))
    if s.include_lint_findings:
        min_rank = Severity(s.lint_min_severity).rank
        findings += [f for f in state.get("lint_findings", []) if f.severity.rank >= min_rank]
    already = deps.source.existing_fingerprints()
    findings = [f for f in findings if f.fingerprint not in already]
    # LLM findings first, then by severity; cap to avoid flooding the PR.
    findings.sort(key=lambda f: (f.source != "llm", -f.severity.rank, -f.confidence))
    return findings[: s.max_comments]


def post_review(state: ReviewState, deps: Deps) -> dict:
    inline = select_findings(state, deps)
    body = render_summary(state, inline, deps)
    comments = [InlineComment(f.path, f.line, render_comment(f)) for f in inline]
    url = deps.source.publish_review(state["pr"], body, comments)

    exit_code = 0
    fail_on = deps.settings.fail_on.lower()
    if fail_on in Severity.__members__:
        threshold = Severity(fail_on).rank
        posted = inline + state.get("general_findings", [])
        if any(f.severity.rank >= threshold for f in posted):
            exit_code = 1
    return {"review_url": url, "exit_code": exit_code}
