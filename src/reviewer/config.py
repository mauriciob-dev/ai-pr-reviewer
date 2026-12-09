"""Runtime configuration, read once from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# Files that never deserve an LLM review: generated, vendored or binary.
DEFAULT_IGNORE_PATTERNS = (
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "Gemfile.lock",
    "poetry.lock",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.svg",
    "*.png",
    "*.jpg",
    "*.gif",
    "*.pdf",
    "db/schema.rb",
    "vendor/*",
    "node_modules/*",
    "dist/*",
)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    model: str = field(default_factory=lambda: os.getenv("REVIEWER_MODEL", "gpt-4.1-mini"))
    # Hard limits that keep cost and latency bounded on huge PRs.
    max_files: int = field(default_factory=lambda: int(os.getenv("REVIEWER_MAX_FILES", "20")))
    max_patch_chars: int = field(
        default_factory=lambda: int(os.getenv("REVIEWER_MAX_PATCH_CHARS", "12000"))
    )
    max_agent_steps: int = field(
        default_factory=lambda: int(os.getenv("REVIEWER_MAX_AGENT_STEPS", "6"))
    )
    max_comments: int = field(default_factory=lambda: int(os.getenv("REVIEWER_MAX_COMMENTS", "15")))
    max_concurrency: int = field(
        default_factory=lambda: int(os.getenv("REVIEWER_MAX_CONCURRENCY", "4"))
    )
    min_confidence: float = field(
        default_factory=lambda: float(os.getenv("REVIEWER_MIN_CONFIDENCE", "0.6"))
    )
    include_lint_findings: bool = field(
        default_factory=lambda: _env_bool("REVIEWER_INCLUDE_LINT", True)
    )
    # Linter findings below this severity are given to the LLM as context but not posted.
    lint_min_severity: str = field(
        default_factory=lambda: os.getenv("REVIEWER_LINT_MIN_SEVERITY", "medium")
    )
    # "none" | "low" | "medium" | "high" | "critical": exit code 1 when a finding
    # at or above this severity is posted, so the Action can gate merges.
    fail_on: str = field(default_factory=lambda: os.getenv("REVIEWER_FAIL_ON", "none"))
    ignore_patterns: tuple[str, ...] = DEFAULT_IGNORE_PATTERNS
