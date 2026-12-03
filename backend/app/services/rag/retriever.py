"""Hybrid retrieval: semantic (vector) + keyword (BM25), fused with Reciprocal
Rank Fusion, optionally reranked with a cross-encoder, then diversified so a
single long document cannot crowd out the rest."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.db import Database

from .embeddings import EmbeddingProvider
from .keyword_index import KeywordIndex
from .vector_store import VectorStore

log = logging.getLogger(__name__)

_NAME = re.compile(r"\b(mr\.?\s+)?(lee kuan yew'?s?|lee'?s?|lky'?s?|harry lee)\b", re.I)


@dataclass
class RetrievedChunk:
    id: str
    doc_id: str
    text: str
    title: str
    date: str | None
    year: int | None
    doc_type: str | None
    source_kind: str | None
    layer: str | None
    url: str | None
    author: str | None
    section: str | None
    page_start: int | None
    page_end: int | None
    score: float = 0.0               # final ranking score (RRF or reranker)
    similarity: float | None = None  # cosine similarity to the query, if semantic hit
    keyword_score: float | None = None

    def citation_label(self) -> str:
        parts = [self.title]
        if self.date:
            # an encyclopedia's date is its revision date, not a publication date of the events
            parts.append(f"rev. {self.date}" if self.doc_type == "encyclopedia" else self.date)
        if self.page_start:
            parts.append(f"p. {self.page_start}" if self.page_start == self.page_end or not self.page_end
                         else f"pp. {self.page_start}-{self.page_end}")
        elif self.section and self.section != "Introduction":
            parts.append(f'section "{self.section}"')
        return ", ".join(parts)


@dataclass
class RetrievalResult:
    query: str
    chunks: list[RetrievedChunk]
    best_similarity: float | None
    sufficient: bool
    timings_ms: dict[str, float] = field(default_factory=dict)


class Retriever:
    def __init__(self, settings: Settings, db: Database, embedder: EmbeddingProvider,
                 store: VectorStore, keyword: KeywordIndex):
        self.s = settings
        self.db = db
        self.embedder = embedder
        self.store = store
        self.keyword = keyword
        self._reranker = None

    # ------------------------------------------------------------------ helpers
    def _get_reranker(self):
        if self._reranker is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            log.info("Loading reranker %s", self.s.reranker_model)
            self._reranker = TextCrossEncoder(model_name=self.s.reranker_model,
                                              cache_dir=str(self.s.model_cache_dir))
        return self._reranker

    def refresh_keyword_index(self) -> None:
        self.keyword.build(self.db.all_chunks())

    # ------------------------------------------------------------------ retrieve
    def retrieve(self, query: str, top_k: int | None = None, filters: dict[str, Any] | None = None,
                 mode: str | None = None, use_reranker: bool | None = None,
                 primary_boost: float | None = None) -> RetrievalResult:
        top_k = top_k or self.s.top_k
        mode = mode or self.s.retrieval_mode
        use_reranker = self.s.use_reranker if use_reranker is None else use_reranker
        cand_k = max(self.s.candidate_k, top_k * 3)
        timings: dict[str, float] = {}

        sem: list[tuple[str, float]] = []
        kw: list[tuple[str, float]] = []
        t0 = time.perf_counter()
        if mode in ("hybrid", "semantic"):
            qv = self.embedder.embed_query(query)
            sem = self.store.query(qv, cand_k, filters)
        timings["semantic"] = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        if mode in ("hybrid", "keyword"):
            kw = self.keyword.query(query, cand_k, filters)
        timings["keyword"] = (time.perf_counter() - t0) * 1000

        sims = dict(sem)
        kws = dict(kw)
        fused: dict[str, float] = {}
        for ranked, weight in ((sem, 1.0), (kw, self.s.keyword_weight)):
            for rank, (cid, _) in enumerate(ranked):
                fused[cid] = fused.get(cid, 0.0) + weight / (self.s.rrf_k + rank + 1)
        rows = self.db.get_chunks(list(fused))
        # Optional boost for primary sources (his own words) over third-party accounts.
        boost = self.s.primary_boost if primary_boost is None else primary_boost
        if boost != 1.0:
            for cid, r in rows.items():
                if r["source_kind"] == "primary":
                    fused[cid] *= boost
        order = sorted(fused, key=fused.get, reverse=True)
        cands = [
            RetrievedChunk(
                id=cid, doc_id=r["doc_id"], text=r["text"], title=r["title"], date=r["date"], year=r["year"],
                doc_type=r["doc_type"], source_kind=r["source_kind"], layer=r["layer"], url=r["url"],
                author=r["author"], section=r["section"], page_start=r["page_start"], page_end=r["page_end"],
                score=fused[cid], similarity=sims.get(cid), keyword_score=kws.get(cid),
            )
            for cid in order if (r := rows.get(cid))
        ]

        if use_reranker and cands:
            t0 = time.perf_counter()
            pool = cands[: max(top_k * 4, 20)]
            scores = list(self._get_reranker().rerank(query, [f"{c.title}. {c.text}" for c in pool]))
            for c, sc in zip(pool, scores):
                c.score = float(sc)
            cands = sorted(pool, key=lambda c: c.score, reverse=True)
            timings["rerank"] = (time.perf_counter() - t0) * 1000

        # diversity: at most N chunks per document
        per_doc: dict[str, int] = {}
        final: list[RetrievedChunk] = []
        for c in cands:
            if per_doc.get(c.doc_id, 0) >= self.s.max_chunks_per_doc:
                continue
            per_doc[c.doc_id] = per_doc.get(c.doc_id, 0) + 1
            final.append(c)
            if len(final) >= top_k:
                break

        best = max((s for _, s in sem), default=None)
        # Evidence sufficiency is judged on the query WITHOUT his name: every question
        # mentions "Lee Kuan Yew", which matches his biography regardless of topic
        # (e.g. "What did Lee Kuan Yew think about AI?"). Chosen by evaluation.
        if best is not None and _NAME.search(query):
            stripped = _NAME.sub(" ", query).strip()
            if stripped:
                hits = self.store.query(self.embedder.embed_query(stripped), 1, filters)
                best = hits[0][1] if hits else best
        sufficient = bool(final) and (best is None or best >= self.s.min_relevance)
        return RetrievalResult(query=query, chunks=final, best_similarity=best, sufficient=sufficient,
                               timings_ms=timings)
