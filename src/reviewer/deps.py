"""Dependencies injected into every node (sources, settings, LLM, usage tracker).

Injecting them instead of importing globals is what makes the graph testable
with a fake LLM and a local diff.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel

from reviewer.config import Settings
from reviewer.cost import Usage, summarize
from reviewer.sources import PRSource


@dataclass
class Deps:
    source: PRSource
    llm: BaseChatModel
    settings: Settings = field(default_factory=Settings)
    usage: UsageMetadataCallbackHandler = field(default_factory=UsageMetadataCallbackHandler)
    started_at: float = field(default_factory=time.monotonic)

    def total_tokens(self) -> int:
        return sum(u.get("total_tokens", 0) for u in self.usage.usage_metadata.values())

    def usage_summary(self) -> Usage:
        return summarize(self.usage.usage_metadata)

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_at
