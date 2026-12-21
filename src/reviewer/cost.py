"""Turn LangChain usage metadata into a dollar cost.

Prices are list prices in USD per 1M tokens (input, cached input, output). They
change: override with REVIEWER_PRICE_INPUT / REVIEWER_PRICE_CACHED / REVIEWER_PRICE_OUTPUT
(applied to every model) instead of trusting this table blindly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

# model prefix -> (input, cached input, output) USD per 1M tokens
PRICES: dict[str, tuple[float, float, float]] = {
    "gpt-4.1": (2.00, 0.50, 8.00),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
    "gpt-4.1-nano": (0.10, 0.025, 0.40),
    "gpt-4o": (2.50, 1.25, 10.00),
    "gpt-4o-mini": (0.15, 0.075, 0.60),
    "o4-mini": (1.10, 0.275, 4.40),
    "gpt-5": (1.25, 0.125, 10.00),
    "gpt-5-mini": (0.25, 0.025, 2.00),
    "gpt-5-nano": (0.05, 0.005, 0.40),
}


def price_for(model: str) -> tuple[float, float, float] | None:
    """Longest matching prefix, so "gpt-4.1-mini-2025-04-14" is priced as gpt-4.1-mini."""
    env = [os.getenv(f"REVIEWER_PRICE_{k}") for k in ("INPUT", "CACHED", "OUTPUT")]
    if env[0] and env[2]:
        return float(env[0]), float(env[1] or env[0]), float(env[2])
    matches = [p for p in PRICES if model.startswith(p)]
    return PRICES[max(matches, key=len)] if matches else None


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = 0.0  # None when some model has no known price

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def describe(self) -> str:
        cost = "cost n/a" if self.cost_usd is None else f"${self.cost_usd:.4f}"
        tokens = f"{self.input_tokens:,} in / {self.output_tokens:,} out"
        return f"{self.total_tokens:,} tokens ({tokens}) · {cost}"


def summarize(usage_metadata: dict[str, dict]) -> Usage:
    """usage_metadata is UsageMetadataCallbackHandler.usage_metadata: {model_name: usage}."""
    inp = cached = out = 0
    cost: float | None = 0.0
    for model, u in usage_metadata.items():
        i, o = u.get("input_tokens", 0), u.get("output_tokens", 0)
        c = (u.get("input_token_details") or {}).get("cache_read", 0) or 0
        inp, cached, out = inp + i, cached + c, out + o
        price = price_for(model)
        if price is None or cost is None:
            cost = None
            continue
        p_in, p_cached, p_out = price
        cost += ((i - c) * p_in + c * p_cached + o * p_out) / 1_000_000
    return Usage(inp, cached, out, cost)
