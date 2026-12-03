"""Anthropic Claude provider (official `anthropic` SDK, async streaming)."""
from __future__ import annotations

import logging
from typing import AsyncIterator

from .base import LLMError, LLMProvider

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, max_tokens: int, timeout: float,
                 effort: str = "medium", fallbacks: str = "default"):
        import anthropic

        # api_key="" -> let the SDK resolve credentials (ANTHROPIC_API_KEY, auth token, `ant` profile)
        self._client = anthropic.AsyncAnthropic(api_key=api_key or None, timeout=timeout, max_retries=2)
        self._anthropic = anthropic
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        self.fallbacks = fallbacks

    def _params(self, system: str, messages: list[dict], max_tokens: int) -> dict:
        return {
            "model": self.model,
            "max_tokens": max_tokens,
            # Stable system prompt -> cacheable prefix
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.effort},
        }

    async def stream(self, system: str, messages: list[dict], max_tokens: int | None = None) -> AsyncIterator[str]:
        a = self._anthropic
        params = self._params(system, messages, max_tokens or self.max_tokens)
        try:
            if self.fallbacks and self.fallbacks != "off":
                cm = self._client.beta.messages.stream(**params, betas=[FALLBACK_BETA], fallbacks=self.fallbacks)
            else:
                cm = self._client.messages.stream(**params)
            async with cm as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
            if final.stop_reason == "refusal":
                yield ("\n\n_The model declined to answer this request._")
            elif final.stop_reason == "max_tokens":
                yield "\n\n_[Response truncated at the token limit.]_"
        except a.AuthenticationError as e:
            raise LLMError("The Anthropic API key is missing or invalid. Set ANTHROPIC_API_KEY on the backend.") from e
        except a.PermissionDeniedError as e:
            raise LLMError("The Anthropic API key is not permitted to use this model.") from e
        except a.NotFoundError as e:
            raise LLMError(f"Model '{self.model}' was not found. Check ANTHROPIC_MODEL.") from e
        except a.RateLimitError as e:
            raise LLMError("The language model is rate-limited right now. Please retry shortly.", retryable=True) from e
        except a.BadRequestError as e:
            log.error("Anthropic bad request: %s", e)
            raise LLMError("The language model rejected the request (bad request). See server logs.") from e
        except a.APIStatusError as e:
            log.error("Anthropic API error %s: %s", e.status_code, e)
            raise LLMError("The language model service returned an error. Please retry.", retryable=True) from e
        except a.APIConnectionError as e:
            raise LLMError("Could not reach the Anthropic API (network error).", retryable=True) from e
        except TypeError as e:
            # Missing credentials surface as TypeError from the SDK auth resolver.
            if "api_key" in str(e) or "auth" in str(e).lower():
                raise LLMError("No Anthropic credentials configured. Set ANTHROPIC_API_KEY on the backend.") from e
            raise
