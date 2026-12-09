"""Domain models. Pydantic gives us validation of LLM output for free."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"

    @property
    def rank(self) -> int:
        return ["low", "medium", "high", "critical"].index(self.value)


SEVERITY_ALIASES = {
    "info": "low",
    "minor": "low",
    "trivial": "low",
    "moderate": "medium",
    "major": "high",
    "blocker": "critical",
    "severe": "critical",
}
CATEGORY_ALIASES = {
    "vulnerability": "security",
    "correctness": "bug",
    "logic": "bug",
    "error-handling": "bug",
    "perf": "performance",
    "testing": "tests",
    "test": "tests",
    "readability": "maintainability",
}


def _normalize(value, enum_cls, aliases: dict, default: str):
    """LLMs often answer "High", "HIGH" or "moderate". Map them instead of failing."""
    if isinstance(value, enum_cls) or value is None:
        return value
    key = str(value).strip().lower().replace(" ", "-")
    key = aliases.get(key, key)
    return key if key in enum_cls.__members__ else default


class Category(StrEnum):
    security = "security"
    bug = "bug"
    performance = "performance"
    tests = "tests"
    maintainability = "maintainability"
    style = "style"


class FileChange(BaseModel):
    """One file touched by the PR, plus the line numbers we may comment on."""

    path: str
    status: str = "modified"  # added | modified | removed | renamed
    patch: str = ""
    additions: int = 0
    deletions: int = 0
    added_lines: list[int] = Field(default_factory=list)
    commentable_lines: list[int] = Field(default_factory=list)


class PullRequest(BaseModel):
    repo: str  # "owner/name"
    number: int
    title: str = ""
    body: str = ""
    head_sha: str = ""
    base_ref: str = ""


# ---------- LLM structured outputs ----------


class FilePlan(BaseModel):
    path: str
    skip: bool = Field(description="True if the change is trivial and needs no review")
    focus: list[Category] = Field(default_factory=list, description="What to look for in this file")
    reason: str = Field(default="", description="One short sentence")


class ReviewPlan(BaseModel):
    files: list[FilePlan]


class Finding(BaseModel):
    path: str
    line: int = Field(description="Line number in the NEW version of the file")
    severity: Severity
    category: Category
    title: str = Field(description="Short headline, max ~10 words")
    message: str = Field(description="What is wrong and why it matters")
    suggestion: str = Field(default="", description="Concrete fix, may include code")
    confidence: float = Field(ge=0.0, le=1.0)
    source: str = "llm"  # llm | linter

    @field_validator("severity", mode="before")
    @classmethod
    def _severity(cls, v):
        return _normalize(v, Severity, SEVERITY_ALIASES, "medium")

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, v):
        return _normalize(v, Category, CATEGORY_ALIASES, "bug")

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, v):
        v = float(v)
        return v / 100 if v > 1 else v  # "85" -> 0.85

    def fingerprint(self, line_text: str = "") -> str:
        """Stable id used to avoid re-posting the same issue on new pushes.

        Based on the *content* of the flagged line, not its number (numbers shift
        between commits) nor the title (the LLM rewords it on every run).
        """
        anchor = " ".join(line_text.split()) or str(self.line)
        raw = f"{self.path}|{self.category.value}|{anchor}"
        return hashlib.sha1(raw.encode()).hexdigest()[:12]


class FileReview(BaseModel):
    findings: list[Finding] = Field(default_factory=list)


class Verdict(BaseModel):
    id: int = Field(description="Index of the finding being judged")
    keep: bool
    severity: Severity | None = Field(default=None, description="Adjusted severity, if any")
    reason: str = ""

    @field_validator("severity", mode="before")
    @classmethod
    def _severity(cls, v):
        return _normalize(v, Severity, SEVERITY_ALIASES, None) if v else None


class VerificationResult(BaseModel):
    verdicts: list[Verdict]
