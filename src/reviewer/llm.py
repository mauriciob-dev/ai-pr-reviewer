"""LLM factory. The rest of the code only depends on the LangChain chat-model
interface (bind_tools / with_structured_output), so the provider is swappable."""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel


def default_llm(model: str) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    # temperature 0: reviews should be as reproducible as possible.
    # max_retries handles 429/5xx with exponential backoff.
    return ChatOpenAI(model=model, temperature=0, timeout=90, max_retries=3)


def structured(llm: BaseChatModel, schema: type):
    """Bind a Pydantic schema as the output format.

    function_calling is the most portable method (works across providers and
    tolerates defaults/optional fields). OpenAI's strict json_schema mode gives
    stronger guarantees but rejects some JSON-schema keywords.
    """
    return llm.with_structured_output(schema, method="function_calling")
