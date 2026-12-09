"""Domain models. Pydantic gives us validation of LLM output for free."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, Field


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"

    @property
    def rank(self) -> int:
        return ["low", "medium", "high", "critical"].index(self.value)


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

    @property
    def fingerprint(self) -> str:
        """Stable id used to avoid re-posting the same comment on new pushes."""
        raw = f"{self.path}|{self.category.value}|{self.title.strip().lower()}"
        return hashlib.sha1(raw.encode()).hexdigest()[:12]


class FileReview(BaseModel):
    findings: list[Finding] = Field(default_factory=list)


class Verdict(BaseModel):
    id: int = Field(description="Index of the finding being judged")
    keep: bool
    severity: Severity | None = Field(default=None, description="Adjusted severity, if any")
    reason: str = ""


class VerificationResult(BaseModel):
    verdicts: list[Verdict]
