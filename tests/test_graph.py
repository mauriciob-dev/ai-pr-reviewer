"""End-to-end run of the real graph with a fake LLM and a local diff."""

from dataclasses import replace
from pathlib import Path

from reviewer.config import Settings
from reviewer.deps import Deps
from reviewer.graph import run_review
from reviewer.models import Severity
from reviewer.sources import LocalSource

from fakes import FakeLLM, finding

CASE = Path(__file__).parents[1] / "evals/cases/rb_idor"
CTRL = "app/controllers/orders_controller.rb"


def _deps(llm, **settings) -> tuple[Deps, LocalSource]:
    source = LocalSource(diff_path=CASE / "pr.diff", repo_root=CASE / "repo")
    base = replace(Settings(), include_lint_findings=False, **settings)
    return Deps(source=source, llm=llm, settings=base), source


def test_full_review_flow():
    llm = FakeLLM(
        {
            CTRL: [
                finding(CTRL, 9, "IDOR in show"),
                finding(CTRL, 13, "Style nit", sev=Severity.low),  # verifier rejects
                finding(CTRL, 14, "Low confidence", conf=0.3),  # below threshold
            ]
        }
    )
    deps, source = _deps(llm, fail_on="high")
    state = run_review(deps)

    comments = source.published["comments"]
    assert [(c.path, c.line) for c in comments] == [(CTRL, 9)]
    assert "IDOR in show" in comments[0].body
    assert "ai-pr-reviewer:fp=" in comments[0].body
    assert "ai-pr-reviewer:summary sha=local" in source.published["body"]
    assert state["exit_code"] == 1
    # plan -> agent (tool call) -> agent (stop) -> respond -> verify
    assert llm.calls == ["ReviewPlan", "agent", "agent", "FileReview", "VerificationResult"]


def test_already_posted_findings_are_not_repeated():
    first = finding(CTRL, 9, "IDOR in show")
    reworded = finding(CTRL, 9, "Insecure direct object reference")  # LLM rewords titles
    line = (CASE / "repo" / CTRL).read_text().splitlines()[8]
    deps, source = _deps(FakeLLM({CTRL: [reworded]}))
    source.existing_fingerprints = lambda: {first.fingerprint(line)}
    run_review(deps)
    assert source.published["comments"] == []
    assert "already reported" in source.published["body"]


def test_failing_branch_is_reported_not_fatal():
    class Down:
        def invoke(self, messages, config=None):
            raise RuntimeError("model down")

    class Boom(FakeLLM):
        def bind_tools(self, tools):
            return Down()

    deps, source = _deps(Boom())
    state = run_review(deps)
    assert any("model down" in e for e in state["errors"])
    assert "Partial review" in source.published["body"]


def test_committed_diagram_matches_the_compiled_graph():
    from reviewer.graph import draw_mermaid

    committed = (Path(__file__).parents[1] / "docs/graph.mmd").read_text()
    assert committed.strip() == draw_mermaid().strip(), (
        "Graph changed: regenerate with `python -m reviewer graph > docs/graph.mmd`"
    )
