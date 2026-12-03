from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator


class LLMError(RuntimeError):
    """Provider error with a message that is safe to show to end users."""

    def __init__(self, user_message: str, retryable: bool = False):
        super().__init__(user_message)
        self.user_message = user_message
        self.retryable = retryable


class LLMProvider(ABC):
    name: str = "base"
    model: str = ""
    generates: bool = True  # False for the extractive (no-LLM) fallback

    @abstractmethod
    def stream(self, system: str, messages: list[dict]) -> AsyncIterator[str]:
        """Yield text deltas. `messages` are [{"role": "user"|"assistant", "content": str}]."""

    async def complete(self, system: str, messages: list[dict], max_tokens: int | None = None) -> str:
        out: list[str] = []
        async for delta in self.stream(system, messages):
            out.append(delta)
        return "".join(out)

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "generates": self.generates}
