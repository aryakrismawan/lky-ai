"""BM25 keyword index over chunk text (in-memory, rebuilt from SQLite)."""
from __future__ import annotations

import re
import threading
from typing import Any

from rank_bm25 import BM25Okapi

STOPWORDS = set("""
a about above after again against all am an and any are as at be because been before being below between both but by
can could did do does doing down during each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other
our ours ourselves out over own same she should so some such than that the their theirs them themselves then there
these they this those through to too under until up very was we were what when where which while who whom why will
with would you your yours yourself yourselves also lee kuan yew lky mr said says say think thought
""".split())


def _stem(tok: str) -> str:
    for suf in ("ization", "isation", "ations", "ation", "ments", "ment", "ness", "ities", "ity", "ings", "ing",
                "ies", "ied", "ers", "ed", "es", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
            return tok[: -len(suf)]
    return tok


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS and len(t) > 1]


def matches_filters(meta: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    if not filters:
        return True
    for key in ("source_kind", "doc_type", "layer"):
        val = filters.get(key)
        if val:
            allowed = set(val) if isinstance(val, (list, tuple, set)) else {val}
            if meta.get(key) not in allowed:
                return False
    year = meta.get("year")
    if filters.get("year_from") is not None and (year is None or year < int(filters["year_from"])):
        return False
    if filters.get("year_to") is not None and (year is None or year > int(filters["year_to"])):
        return False
    if filters.get("doc_ids") and meta.get("doc_id") not in set(filters["doc_ids"]):
        return False
    return True


class KeywordIndex:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ids: list[str] = []
        self._meta: list[dict[str, Any]] = []
        self._bm25: BM25Okapi | None = None

    def build(self, chunks: list[dict[str, Any]]) -> None:
        corpus = [tokenize(f"{c.get('title') or ''} {c.get('section') or ''} {c['text']}") for c in chunks]
        with self._lock:
            self._ids = [c["id"] for c in chunks]
            self._meta = [{k: c.get(k) for k in ("doc_id", "source_kind", "doc_type", "layer", "year")} for c in chunks]
            self._bm25 = BM25Okapi(corpus) if corpus else None

    def __len__(self) -> int:
        return len(self._ids)

    def query(self, text: str, k: int, filters: dict[str, Any] | None = None) -> list[tuple[str, float]]:
        toks = tokenize(text)
        with self._lock:
            if not self._bm25 or not toks:
                return []
            scores = self._bm25.get_scores(toks)
            order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
            out: list[tuple[str, float]] = []
            for i in order:
                if scores[i] <= 0:
                    break
                if matches_filters(self._meta[i], filters):
                    out.append((self._ids[i], float(scores[i])))
                    if len(out) >= k:
                        break
            return out
