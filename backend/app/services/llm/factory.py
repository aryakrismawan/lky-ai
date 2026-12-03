from __future__ import annotations

import logging
import os
from pathlib import Path

from app.core.config import Settings

from .base import LLMError, LLMProvider
from .extractive_provider import ExtractiveProvider

log = logging.getLogger(__name__)


def _anthropic_credentials_available(s: Settings) -> bool:
    if s.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    # `ant auth login` profile, which the SDK resolves automatically
    return (Path.home() / ".config" / "anthropic").exists()


def build_llm(s: Settings, provider: str | None = None) -> tuple[LLMProvider, str | None]:
    """Return (provider, warning). Missing credentials fall back to the extractive
    provider, which labels every response as 'not a generated answer'. It never
    fakes an LLM."""
    provider = provider or s.llm_provider
    try:
        if provider == "anthropic":
            if not _anthropic_credentials_available(s):
                raise LLMError("LLM_PROVIDER=anthropic but no ANTHROPIC_API_KEY is configured.")
            from .anthropic_provider import AnthropicProvider

            return AnthropicProvider(s.anthropic_api_key, s.anthropic_model, s.llm_max_tokens, s.llm_timeout_s,
                                     effort=s.anthropic_effort, fallbacks=s.anthropic_fallbacks), None
        if provider == "openai":
            from .openai_provider import OpenAIProvider

            return OpenAIProvider(s.openai_api_key, s.openai_model, s.llm_max_tokens, s.llm_timeout_s,
                                  base_url=s.openai_base_url), None
    except LLMError as e:
        msg = f"{e.user_message} Running in extractive (retrieval-only) mode."
        log.warning(msg)
        return ExtractiveProvider(), msg
    return ExtractiveProvider(), None
