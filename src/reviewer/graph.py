"""Main graph wiring.

START
  │
fetch_pr ──(no files)──────────────────────────────► END
  │
static_analysis
  │
plan_review
  │  fan-out: one Send() per file that needs review
  ├──► review_file(file A) ─┐
  ├──► review_file(file B) ─┤   (parallel ReAct sub-agents)
  └──► review_file(file N) ─┘
                            │  fan-in (operator.add reducer)
                         aggregate
                            │
                          verify
                            │
                        post_review
                            │
                           END
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from reviewer.config import Settings
from reviewer.deps import Deps
from reviewer.nodes.aggregate import aggregate
from reviewer.nodes.fetch_pr import fetch_pr
from reviewer.nodes.plan_review import plan_review
from reviewer.nodes.post_review import post_review
from reviewer.nodes.review_file import build_file_agent, review_file
from reviewer.nodes.static_analysis import static_analysis
from reviewer.nodes.verify import verify
from reviewer.state import FileTask, ReviewState
from reviewer.tools import make_tools


def route_after_fetch(state: ReviewState) -> str:
    return "static_analysis" if state.get("files") else END


def fan_out(state: ReviewState) -> list[Send] | str:
    files = {f.path: f for f in state["files"]}
    sends = [
        Send(
            "review_file",
            FileTask(
                pr=state["pr"],
                file=files[p.path],
                plan=p,
                lint_findings=state.get("lint_findings", []),
            ),
        )
        for p in state["plan"]
        if not p.skip and p.path in files
    ]
    return sends or "aggregate"  # everything trivial -> straight to aggregation


def build_graph(deps: Deps):
    file_agent = build_file_agent(
        deps.llm, make_tools(deps.source.repo_root), deps.settings.max_agent_steps
    )

    # Thin closures bind the injected dependencies to each node.
    def _fetch(state: ReviewState):
        return fetch_pr(state, deps)

    def _lint(state: ReviewState):
        return static_analysis(state, deps)

    def _plan(state: ReviewState, config: RunnableConfig):
        return plan_review(state, deps, config)

    def _review(task: FileTask, config: RunnableConfig):
        return review_file(task, deps, file_agent, config)

    def _aggregate(state: ReviewState):
        return aggregate(state, deps)

    def _verify(state: ReviewState, config: RunnableConfig):
        return verify(state, deps, config)

    def _post(state: ReviewState):
        return post_review(state, deps)

    g = StateGraph(ReviewState)
    g.add_node("fetch_pr", _fetch)
    g.add_node("static_analysis", _lint)
    g.add_node("plan_review", _plan)
    g.add_node("review_file", _review)
    g.add_node("aggregate", _aggregate)
    g.add_node("verify", _verify)
    g.add_node("post_review", _post)

    g.add_edge(START, "fetch_pr")
    g.add_conditional_edges("fetch_pr", route_after_fetch, ["static_analysis", END])
    g.add_edge("static_analysis", "plan_review")
    g.add_conditional_edges("plan_review", fan_out, ["review_file", "aggregate"])
    g.add_edge("review_file", "aggregate")
    g.add_edge("aggregate", "verify")
    g.add_edge("verify", "post_review")
    g.add_edge("post_review", END)
    return g.compile()


def run_review(deps: Deps) -> ReviewState:
    graph = build_graph(deps)
    return graph.invoke(
        {},
        {
            "callbacks": [deps.usage],
            "max_concurrency": deps.settings.max_concurrency,
            "recursion_limit": 50,
        },
    )


class _DiagramLLM:
    """Stand-in model: drawing the graph only needs it to be bindable, never called."""

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema, **kwargs):
        return self


def draw_mermaid() -> str:
    """Mermaid diagram of the compiled graph, sub-agent included (xray).

    Generated from the real wiring, so docs/graph.mmd cannot drift from the code
    (tests/test_graph.py checks it).
    """
    stub = SimpleNamespace(
        llm=_DiagramLLM(), source=SimpleNamespace(repo_root=Path(".")), settings=Settings()
    )
    return build_graph(stub).get_graph(xray=1).draw_mermaid()  # type: ignore[arg-type]
