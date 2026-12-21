import pytest

from reviewer.cost import price_for, summarize


def test_dated_model_uses_longest_prefix():
    assert price_for("gpt-4.1-mini-2025-04-14") == price_for("gpt-4.1-mini")
    assert price_for("gpt-4.1-mini") != price_for("gpt-4.1")
    assert price_for("some-unknown-model") is None


def test_cost_counts_cached_input_at_cached_price():
    usage = summarize(
        {
            "gpt-4.1-mini-2025-04-14": {
                "input_tokens": 1_000_000,
                "output_tokens": 100_000,
                "input_token_details": {"cache_read": 500_000},
            }
        }
    )
    # 500k * 0.40 + 500k * 0.10 + 100k * 1.60, per 1M
    assert usage.cost_usd == pytest.approx(0.20 + 0.05 + 0.16)
    assert usage.total_tokens == 1_100_000


def test_unknown_model_cost_is_unavailable_not_zero():
    usage = summarize({"mystery": {"input_tokens": 10, "output_tokens": 5}})
    assert usage.cost_usd is None
    assert "cost n/a" in usage.describe()


def test_env_override(monkeypatch):
    monkeypatch.setenv("REVIEWER_PRICE_INPUT", "1")
    monkeypatch.setenv("REVIEWER_PRICE_OUTPUT", "2")
    usage = summarize({"mystery": {"input_tokens": 1_000_000, "output_tokens": 1_000_000}})
    assert usage.cost_usd == pytest.approx(3.0)
