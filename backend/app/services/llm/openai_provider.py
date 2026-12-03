"""OpenAI provider; with OPENAI_BASE_URL it also serves any OpenAI-compatible
endpoint (Ollama, vLLM, LM Studio, OpenRouter, Groq, ...)."""
from __future__ import annotations

import logging
from typing import AsyncIterator

from .base import LLMError, LLMProvider

log = logging.getLogger(__name__)


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, max_tokens: int, timeout: float, base_url: str = ""):
        import openai

        if not api_key and not base_url:
            raise LLMError("LLM_PROVIDER=openai requires OPENAI_API_KEY (or OPENAI_BASE_URL for a local server).")
        self._openai = openai
        self._client = openai.AsyncOpenAI(api_key=api_key or "not-needed", base_url=base_url or None,
                                          timeout=timeout, max_retries=2)
        self.model = model
        self.max_tokens = max_tokens

    async def stream(self, system: str, messages: list[dict], max_tokens: int | None = None) -> AsyncIterator[str]:
        o = self._openai
        try:
            resp = await self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                max_tokens=max_tokens or self.max_tokens,
                stream=True,
            )
            async for event in resp:
                if event.choices and event.choices[0].delta and event.choices[0].delta.content:
                    yield event.choices[0].delta.content
        except o.AuthenticationError as e:
            raise LLMError("The OpenAI API key is missing or invalid. Set OPENAI_API_KEY on the backend.") from e
        except o.NotFoundError as e:
            raise LLMError(f"Model '{self.model}' was not found. Check OPENAI_MODEL.") from e
        except o.RateLimitError as e:
            raise LLMError("The language model is rate-limited right now. Please retry shortly.", retryable=True) from e
        except o.APIStatusError as e:
            log.error("OpenAI API error %s: %s", e.status_code, e)
            raise LLMError("The language model service returned an error. Please retry.", retryable=True) from e
        except o.APIConnectionError as e:
            raise LLMError("Could not reach the language model endpoint (network error).", retryable=True) from e
