"""Node 4 - review_file (ReAct sub-agent, one instance per file, run in parallel).

The main graph fans out with Send(): every non-skipped file gets its own
branch running this sub-graph:

    agent --(tool_calls?)--> tools --> agent ... --> respond --> END

- agent:   LLM with tools bound. Decides to call a tool or stop.
- tools:   executes the requested tools (read_file, search_code, find_tests).
- respond: forces the final answer into the FileReview schema.

The loop is explicit (not a black-box prebuilt agent) so we control the step
budget and the final structured output.
"""

from __future__ import annotations

import logging
from typing import Annotated, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from reviewer.deps import Deps
from reviewer.diff_utils import annotate_patch
from reviewer.llm import structured
from reviewer.models import FileReview
from reviewer.prompts import RESPOND_INSTRUCTION, REVIEW_SYSTEM, REVIEW_USER
from reviewer.state import FileTask

log = logging.getLogger(__name__)


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    steps: int
    path: str
    review: FileReview | None


def build_file_agent(llm: BaseChatModel, tools: list[BaseTool], max_steps: int):
    llm_with_tools = llm.bind_tools(tools)
    structured_llm = structured(llm, FileReview)

    def agent(state: AgentState, config: RunnableConfig) -> dict:
        response = llm_with_tools.invoke(state["messages"], config)
        return {"messages": [response], "steps": state["steps"] + 1}

    def should_continue(state: AgentState) -> str:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls and state["steps"] < max_steps:
            return "tools"
        return "respond"

    def respond(state: AgentState, config: RunnableConfig) -> dict:
        messages = list(state["messages"])
        # If we stopped because of the step budget, the last AI message has tool
        # calls without answers; the API rejects that, so drop it.
        if isinstance(messages[-1], AIMessage) and messages[-1].tool_calls:
            messages = messages[:-1]
        messages.append(HumanMessage(RESPOND_INSTRUCTION.format(path=state["path"])))
        return {"review": structured_llm.invoke(messages, config)}

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    graph.add_node("respond", respond)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, ["tools", "respond"])
    graph.add_edge("tools", "agent")
    graph.add_edge("respond", END)
    return graph.compile()


def review_file(task: FileTask, deps: Deps, file_agent, config: RunnableConfig | None) -> dict:
    file, plan, pr = task["file"], task["plan"], task["pr"]
    lint = [
        f"- line {f.line}: {f.title} {f.message}"
        for f in task["lint_findings"]
        if f.path == file.path
    ]
    messages = [
        SystemMessage(REVIEW_SYSTEM.format(focus=", ".join(c.value for c in plan.focus))),
        HumanMessage(
            REVIEW_USER.format(
                title=pr.title,
                body=(pr.body or "")[:1500],
                path=file.path,
                status=file.status,
                lint="\n".join(lint) or "(nothing)",
                diff=annotate_patch(file.patch),
            )
        ),
    ]
    try:
        result = file_agent.invoke(
            {"messages": messages, "steps": 0, "path": file.path, "review": None},
            {**(config or {}), "recursion_limit": deps.settings.max_agent_steps * 2 + 5},
        )
    except Exception as exc:  # noqa: BLE001 - one bad file must not kill the whole review
        log.exception("Review failed for %s", file.path)
        return {"errors": [f"{file.path}: {type(exc).__name__}: {exc}"]}

    review: FileReview | None = result.get("review")
    findings = []
    for f in review.findings if review else []:
        # Never trust the model with identity fields.
        findings.append(f.model_copy(update={"path": file.path, "source": "llm"}))
    log.info("%s: %d findings in %d steps", file.path, len(findings), result.get("steps", 0))
    return {"findings": findings}
