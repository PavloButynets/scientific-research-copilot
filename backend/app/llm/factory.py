from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
from app.llm.base import LLMProvider


@lru_cache
def get_llm() -> LLMProvider | None:
    """Return the configured LLM provider, or None when no provider is configured."""
    s = get_settings()
    if not s.llm_configured:
        return None
    if s.llm_provider == "anthropic":
        from app.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(s)
    from app.llm.openai_compatible import OpenAICompatibleProvider

    return OpenAICompatibleProvider(s)
