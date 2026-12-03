"""ChromaDB wrapper. Embeddings are computed by our own EmbeddingProvider and
passed explicitly, so the embedding model can be swapped independently."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def _meta_where(filters: dict[str, Any] | None) -> dict[str, Any] | None:
    """Translate API filters into a Chroma `where` clause."""
    if not filters:
        return None
    clauses: list[dict[str, Any]] = []
    for key in ("source_kind", "doc_type", "layer"):
        val = filters.get(key)
        if not val:
            continue
        if isinstance(val, (list, tuple)):
            clauses.append({key: {"$in": list(val)}})
        else:
            clauses.append({key: val})
    if filters.get("year_from") is not None:
        clauses.append({"year": {"$gte": int(filters["year_from"])}})
    if filters.get("year_to") is not None:
        clauses.append({"year": {"$lte": int(filters["year_to"])}})
    if filters.get("doc_ids"):
        clauses.append({"doc_id": {"$in": list(filters["doc_ids"])}})
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


class VectorStore:
    def __init__(self, persist_dir: Path, collection: str, embedding_model_id: str):
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self._client = chromadb.PersistentClient(
            path=str(persist_dir), settings=ChromaSettings(anonymized_telemetry=False)
        )
        # One collection per embedding model: vectors from different models are not comparable.
        safe = "".join(ch if ch.isalnum() else "_" for ch in embedding_model_id)[:40]
        self.name = f"{collection}__{safe}"
        self._col = self._client.get_or_create_collection(name=self.name, metadata={"hnsw:space": "cosine"})

    def count(self) -> int:
        return self._col.count()

    def upsert(self, ids: list[str], embeddings: list[list[float]], metadatas: list[dict], documents: list[str]) -> None:
        clean_meta = [{k: v for k, v in m.items() if v is not None} for m in metadatas]
        for i in range(0, len(ids), 500):
            self._col.upsert(ids=ids[i:i + 500], embeddings=embeddings[i:i + 500],
                             metadatas=clean_meta[i:i + 500], documents=documents[i:i + 500])

    def delete_doc(self, doc_id: str) -> None:
        self._col.delete(where={"doc_id": doc_id})

    def query(self, embedding: list[float], k: int, filters: dict[str, Any] | None = None) -> list[tuple[str, float]]:
        """Return [(chunk_id, cosine_similarity)] best first."""
        n = self.count()
        if n == 0:
            return []
        res = self._col.query(query_embeddings=[embedding], n_results=min(k, n),
                              where=_meta_where(filters), include=["distances"])
        ids = res["ids"][0]
        dists = res["distances"][0]
        return [(i, 1.0 - float(d)) for i, d in zip(ids, dists)]

    def reset(self) -> None:
        self._client.delete_collection(self.name)
        self._col = self._client.get_or_create_collection(name=self.name, metadata={"hnsw:space": "cosine"})
