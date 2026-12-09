"""Dependencies injected into every node (sources, settings, LLM, usage tracker).

Injecting them instead of importing globals is what makes the graph testable
with a fake LLM and a local diff.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel

from reviewer.config import Settings
from reviewer.sources import PRSource


@dataclass
class Deps:
    source: PRSource
    llm: BaseChatModel
    settings: Settings = field(default_factory=Settings)
    usage: UsageMetadataCallbackHandler = field(default_factory=UsageMetadataCallbackHandler)

    def total_tokens(self) -> int:
        return sum(u.get("total_tokens", 0) for u in self.usage.usage_metadata.values())
