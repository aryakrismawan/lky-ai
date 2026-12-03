"""Chat orchestration: query analysis -> retrieval -> (optional web search) ->
persona prompt -> streamed generation -> grounding validation -> persistence."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator

from app.core.container import Services
from app.prompts.persona import PERSONA_VERSION, SYSTEM_PROMPT, build_user_turn
from app.services.llm.base import LLMError
from app.services.rag.grounding import validate_answer
from app.services.rag.query import analyze
from app.services.rag.retriever import RetrievedChunk
from app.services.web_search import web_search

log = logging.getLogger(__name__)


@dataclass
class ChatEvent:
    type: str  # meta | token | done | error
    data: dict[str, Any]


def source_payload(chunks: list[RetrievedChunk]) -> list[dict[str, Any]]:
    out = []
    for i, c in enumerate(chunks, start=1):
        excerpt = " ".join(c.text.split())
        out.append({
            "n": i, "chunk_id": c.id, "doc_id": c.doc_id, "title": c.title, "date": c.date,
            "doc_type": c.doc_type, "source_kind": c.source_kind, "layer": c.layer, "url": c.url,
            "section": c.section, "page_start": c.page_start, "page_end": c.page_end,
            "label": c.citation_label(),
            "excerpt": excerpt[:900] + (" ..." if len(excerpt) > 900 else ""),
            "similarity": round(c.similarity, 4) if c.similarity is not None else None,
        })
    return out


def _history_for_llm(messages: list[dict], max_turns: int) -> list[dict]:
    """Previous turns as plain text (without their source blocks) to keep the
    prompt small. Must alternate user/assistant and start with user."""
    hist = [{"role": m["role"], "content": m["content"]} for m in messages
            if m["role"] in ("user", "assistant") and m["content"].strip()]
    hist = hist[-max_turns * 2:]
    while hist and hist[0]["role"] != "user":
        hist.pop(0)
    # collapse accidental consecutive same-role entries (e.g. a failed generation)
    clean: list[dict] = []
    for m in hist:
        if clean and clean[-1]["role"] == m["role"]:
            clean[-1] = m
        else:
            clean.append(m)
    if clean and clean[-1]["role"] == "user":  # last turn had no answer; drop it
        clean.pop()
    return clean


class ChatService:
    def __init__(self, svc: Services):
        self.svc = svc
        self.s = svc.settings

    async def stream_answer(self, question: str, conversation_id: str | None = None,
                            filters: dict | None = None) -> AsyncIterator[ChatEvent]:
        db = self.svc.db
        t_start = time.perf_counter()

        conv = db.get_conversation(conversation_id) if conversation_id else None
        if conv is None:
            title = question.strip().replace("\n", " ")
            conv = db.create_conversation(title[:70] + ("..." if len(title) > 70 else ""))
        cid = conv["id"]
        prior = db.get_messages(cid)
        history = _history_for_llm(prior, self.s.history_turns)
        db.add_message(cid, "user", question)

        qa = analyze(question, prior)
        try:
            retrieval = await asyncio.to_thread(self.svc.retriever.retrieve, qa.retrieval_query, None, filters)
        except Exception:
            log.exception("Retrieval failed")
            yield ChatEvent("error", {"message": "Knowledge-base retrieval failed. See server logs.",
                                      "conversation_id": cid})
            return
        web = await web_search(self.s, question) if qa.contemporary else []
        sources = source_payload(retrieval.chunks)

        yield ChatEvent("meta", {
            "conversation_id": cid, "conversation_title": conv["title"], "mode": qa.mode,
            "contemporary": qa.contemporary, "retrieval_query": qa.retrieval_query,
            "evidence_sufficient": retrieval.sufficient,
            "best_similarity": retrieval.best_similarity, "sources": sources,
            "web_sources": [{"n": i, "title": w["title"], "url": w["url"]} for i, w in enumerate(web, 1)],
            "provider": self.svc.llm.describe(), "provider_warning": self.svc.llm_warning,
        })

        user_turn = build_user_turn(question, retrieval.chunks, qa.mode, qa.contemporary, retrieval.sufficient, web)
        messages = history + [{"role": "user", "content": user_turn}]
        parts: list[str] = []
        try:
            async for delta in self.svc.llm.stream(SYSTEM_PROMPT, messages):
                parts.append(delta)
                yield ChatEvent("token", {"text": delta})
        except LLMError as e:
            yield ChatEvent("error", {"message": e.user_message, "retryable": e.retryable, "conversation_id": cid})
            return
        except Exception:
            log.exception("Generation failed")
            yield ChatEvent("error", {"message": "Answer generation failed unexpectedly.", "conversation_id": cid})
            return

        answer = "".join(parts)
        final, grounding = validate_answer(answer, retrieval.chunks, n_web=len(web),
                                           generated=self.svc.llm.generates)
        grounding["evidence_sufficient"] = retrieval.sufficient
        meta = {
            "mode": qa.mode, "contemporary": qa.contemporary, "sources": sources,
            "web_sources": [{"n": i, "title": w["title"], "url": w["url"]} for i, w in enumerate(web, 1)],
            "grounding": grounding, "provider": self.svc.llm.describe(), "persona_version": PERSONA_VERSION,
            "retrieval_query": qa.retrieval_query, "latency_ms": round((time.perf_counter() - t_start) * 1000),
        }
        msg = db.add_message(cid, "assistant", final, meta)
        yield ChatEvent("done", {"message_id": msg["id"], "conversation_id": cid, "final_text": final,
                                 "grounding": grounding, "latency_ms": meta["latency_ms"]})

    async def answer(self, question: str, conversation_id: str | None = None, filters: dict | None = None) -> dict:
        """Non-streaming convenience wrapper (used by the sync endpoint and evaluation)."""
        result: dict[str, Any] = {"answer": "", "error": None}
        async for ev in self.stream_answer(question, conversation_id, filters):
            if ev.type == "meta":
                result.update(ev.data)
            elif ev.type == "done":
                result["answer"] = ev.data["final_text"]
                result["grounding"] = ev.data["grounding"]
                result["message_id"] = ev.data["message_id"]
                result["latency_ms"] = ev.data["latency_ms"]
            elif ev.type == "error":
                result["error"] = ev.data["message"]
                result["conversation_id"] = ev.data.get("conversation_id")
        return result
