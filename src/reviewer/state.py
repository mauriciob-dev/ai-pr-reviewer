"""Graph state.

`ReviewState` is the shared state of the main graph. Fields annotated with a
reducer (operator.add) are *merged* when several parallel branches write to
them; every other field is simply overwritten by the last writer.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from reviewer.models import FileChange, FilePlan, Finding, PullRequest


class ReviewState(TypedDict, total=False):
    pr: PullRequest
    files: list[FileChange]
    skipped_files: list[str]
    lint_findings: list[Finding]
    plan: list[FilePlan]
    # Written concurrently by every review_file branch -> needs a reducer.
    findings: Annotated[list[Finding], operator.add]
    errors: Annotated[list[str], operator.add]
    final_findings: list[Finding]
    general_findings: list[Finding]  # valid issues whose line is outside the diff
    review_url: str
    exit_code: int


class FileTask(TypedDict):
    """Payload sent to each parallel review_file branch via Send()."""

    pr: PullRequest
    file: FileChange
    plan: FilePlan
    lint_findings: list[Finding]
