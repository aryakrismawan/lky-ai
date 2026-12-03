"""No-LLM fallback. It does NOT generate persona answers: it returns the most
relevant retrieved passages verbatim, clearly labelled, so the application is
usable (and the RAG pipeline inspectable) before an API key is configured."""
from __future__ import annotations

import re
from typing import AsyncIterator

from .base import LLMProvider

NOTICE = ("**No language model is configured, so this is not a generated answer.** "
          "Below are the most relevant passages retrieved from the knowledge base. "
          "Set `LLM_PROVIDER` and an API key on the backend to enable persona responses.")


class ExtractiveProvider(LLMProvider):
    name = "extractive"
    model = "none"
    generates = False

    async def stream(self, system: str, messages: list[dict], max_tokens: int | None = None) -> AsyncIterator[str]:
        user = messages[-1]["content"] if messages else ""
        yield NOTICE + "\n\n"
        blocks = re.findall(r"^\[(\d+)\] (.+?)\n(.*?)(?=\n\n---\n\n|\n\n=====\n\n)", user, re.S | re.M)
        if not blocks:
            yield "_No relevant passages were found in the knowledge base for this question._"
            return
        for num, header, body in blocks[:4]:
            label = header.split(" | ")[0]
            kind = "his own words" if "PRIMARY" in header else "third-party account"
            excerpt = " ".join(body.split())
            if len(excerpt) > 600:
                excerpt = excerpt[:600].rsplit(" ", 1)[0] + " ..."
            yield f"**[{num}] {label}** ({kind})\n\n> {excerpt}\n\n"
