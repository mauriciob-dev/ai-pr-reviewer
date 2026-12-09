"""A deterministic fake chat model, so the whole graph runs in tests without API calls."""

from __future__ import annotations

import re

from langchain_core.messages import AIMessage, ToolMessage

from reviewer.models import (
    Category,
    FilePlan,
    FileReview,
    Finding,
    ReviewPlan,
    Severity,
    Verdict,
    VerificationResult,
)


class _Runnable:
    def __init__(self, fn):
        self._fn = fn

    def invoke(self, messages, config=None):
        return self._fn(messages)


class FakeLLM:
    """Scripted behaviour:
    - plan: review every file, skip *.md
    - agent: first turn calls read_file on the file under review, second turn stops
    - FileReview: returns the findings configured per path
    - verify: rejects findings whose title contains "nit"
    """

    def __init__(self, findings_by_path: dict[str, list[Finding]] | None = None):
        self.findings_by_path = findings_by_path or {}
        self.calls: list[str] = []

    @staticmethod
    def _path(messages) -> str:
        text = "\n".join(str(m.content) for m in messages)
        match = re.search(r"File: (\S+)", text)
        return match.group(1) if match else ""

    def bind_tools(self, tools):
        def agent(messages):
            self.calls.append("agent")
            if any(isinstance(m, ToolMessage) for m in messages):
                return AIMessage(content="Context gathered, ready to answer.")
            return AIMessage(
                content="",
                tool_calls=[
                    {"id": "call_1", "name": "read_file", "args": {"path": self._path(messages)}}
                ],
            )

        return _Runnable(agent)

    def with_structured_output(self, schema, **kwargs):
        def run(messages):
            self.calls.append(schema.__name__)
            if schema is ReviewPlan:
                text = str(messages[-1].content)
                paths = re.findall(r"^- (\S+) \(", text, re.M)
                return ReviewPlan(
                    files=[
                        FilePlan(path=p, skip=p.endswith(".md"), focus=[Category.security])
                        for p in paths
                    ]
                )
            if schema is FileReview:
                return FileReview(findings=self.findings_by_path.get(self._path(messages), []))
            if schema is VerificationResult:
                text = str(messages[-1].content)
                titles = re.findall(r'"title": "([^"]*)"', text)
                return VerificationResult(
                    verdicts=[
                        Verdict(id=i, keep="nit" not in t.lower()) for i, t in enumerate(titles)
                    ]
                )
            raise AssertionError(f"unexpected schema {schema}")

        return _Runnable(run)


def finding(
    path: str,
    line: int,
    title: str = "Issue",
    sev: Severity = Severity.high,
    cat: Category = Category.security,
    conf: float = 0.9,
) -> Finding:
    return Finding(
        path=path,
        line=line,
        severity=sev,
        category=cat,
        title=title,
        message="msg",
        suggestion="fix",
        confidence=conf,
    )
