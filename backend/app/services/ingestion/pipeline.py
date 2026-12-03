"""Document ingestion: extract -> clean -> chunk -> embed -> store.

Metadata for a file is read from a sidecar `<file>.meta.json` when present
(produced by `scripts/fetch_sources.py` or written by hand / by the upload
API). Missing fields are inferred conservatively, and anything not known is
left empty rather than guessed.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.db import Database
from app.services.rag.embeddings import EmbeddingProvider
from app.services.rag.vector_store import VectorStore

from .chunking import chunk_segments
from .cleaning import clean_text, normalize_unicode
from .loaders import LOADERS, Segment, load_document

log = logging.getLogger(__name__)

DOC_TYPES = {"speech", "interview", "encyclopedia", "article", "book", "parliamentary", "report", "other"}
SOURCE_KINDS = {"primary", "secondary"}
LAYERS = {"historical", "contemporary"}


@dataclass
class IngestResult:
    doc_id: str
    title: str
    n_chunks: int
    skipped: bool = False
    reason: str = ""


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:80] or "doc"


def file_checksum(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def sidecar_path(path: Path) -> Path:
    return path.with_name(path.name + ".meta.json")


def read_sidecar(path: Path) -> dict[str, Any]:
    sp = sidecar_path(path)
    if sp.exists():
        return json.loads(sp.read_text(encoding="utf-8"))
    return {}


def _year_from(date: str | None) -> int | None:
    if not date:
        return None
    m = re.match(r"(\d{4})", str(date))
    return int(m.group(1)) if m else None


def normalize_metadata(meta: dict[str, Any], path: Path) -> dict[str, Any]:
    m = dict(meta)
    m["id"] = slugify(m.get("id") or path.stem)
    m["title"] = (m.get("title") or path.stem.replace("_", " ").replace("-", " ")).strip()
    m["date"] = m.get("date") or None
    # An explicit "year": null is respected (e.g. encyclopedia revision dates are not event years).
    m["year"] = m["year"] if "year" in m else _year_from(m.get("date"))
    m["doc_type"] = m.get("doc_type") if m.get("doc_type") in DOC_TYPES else "other"
    # Unknown provenance defaults to "secondary": we never assume text is his own words.
    m["source_kind"] = m.get("source_kind") if m.get("source_kind") in SOURCE_KINDS else "secondary"
    if m.get("layer") not in LAYERS:
        m["layer"] = "contemporary" if (m["year"] and m["year"] > 2015) else "historical"
    return m


def contextual_text(doc: dict[str, Any], section: str | None, text: str) -> str:
    """Text actually embedded: a short header situates the chunk (title/date/section)."""
    header = doc["title"]
    if doc.get("date"):
        header += f" ({doc['date']})"
    if section and section != "Introduction":
        header += f" - {section}"
    return f"{header}\n{text}"


class IngestionService:
    def __init__(self, settings: Settings, db: Database, embedder: EmbeddingProvider, store: VectorStore):
        self.s = settings
        self.db = db
        self.embedder = embedder
        self.store = store

    def ingest_file(self, path: Path, meta: dict[str, Any] | None = None, force: bool = False) -> IngestResult:
        path = Path(path)
        meta = normalize_metadata({**read_sidecar(path), **(meta or {})}, path)
        checksum = file_checksum(path)
        if not force and self.db.document_checksum(meta["id"]) == checksum:
            return IngestResult(meta["id"], meta["title"], 0, skipped=True, reason="unchanged")

        segments = load_document(path)
        cleaned = [Segment(text=clean_text(s.text), page=s.page,
                           section=normalize_unicode(s.section).strip() if s.section else None) for s in segments]
        cleaned = [s for s in cleaned if s.text]
        if not cleaned:
            return IngestResult(meta["id"], meta["title"], 0, skipped=True, reason="no extractable text")

        chunks = chunk_segments(cleaned, self.s.chunk_size_tokens, self.s.chunk_overlap_tokens)
        doc = {**meta, "file_path": str(path), "checksum": checksum,
               "extra": {k: v for k, v in meta.items() if k not in {
                   "id", "title", "author", "date", "year", "doc_type", "source_kind", "layer", "url",
                   "license", "publisher"}}}
        chunk_rows = [
            {"id": f"{doc['id']}::{c.idx:04d}", "idx": c.idx, "text": c.text, "section": c.section,
             "page_start": c.page_start, "page_end": c.page_end, "n_tokens": c.n_tokens}
            for c in chunks
        ]
        vectors = self.embedder.embed_documents([contextual_text(doc, c.section, c.text) for c in chunks])

        self.store.delete_doc(doc["id"])
        self.store.upsert(
            ids=[r["id"] for r in chunk_rows],
            embeddings=vectors,
            metadatas=[{"doc_id": doc["id"], "source_kind": doc["source_kind"], "doc_type": doc["doc_type"],
                        "layer": doc["layer"], "year": doc["year"]} for _ in chunk_rows],
            documents=[r["text"] for r in chunk_rows],
        )
        self.db.upsert_document(doc, chunk_rows)
        log.info("Ingested %s (%d chunks)", doc["id"], len(chunk_rows))
        return IngestResult(doc["id"], doc["title"], len(chunk_rows))

    def ingest_directory(self, directory: Path, force: bool = False) -> list[IngestResult]:
        results: list[IngestResult] = []
        files = sorted(p for p in Path(directory).rglob("*")
                       if p.is_file() and p.suffix.lower() in LOADERS and not p.name.endswith(".meta.json"))
        for p in files:
            try:
                results.append(self.ingest_file(p, force=force))
            except Exception as e:  # keep going; report per-file failures
                log.exception("Failed to ingest %s", p)
                results.append(IngestResult(slugify(p.stem), p.name, 0, skipped=True, reason=f"error: {e}"))
        return results

    def delete(self, doc_id: str) -> None:
        self.store.delete_doc(doc_id)
        self.db.delete_document(doc_id)

    def reindex_vectors(self) -> int:
        """Re-embed every stored chunk (e.g. after switching embedding model)."""
        self.store.reset()
        docs = {d["id"]: d for d in self.db.list_documents()}
        chunks = self.db.all_chunks()
        for i in range(0, len(chunks), 256):
            batch = chunks[i:i + 256]
            vecs = self.embedder.embed_documents(
                [contextual_text(docs[c["doc_id"]], c["section"], c["text"]) for c in batch])
            self.store.upsert(
                ids=[c["id"] for c in batch], embeddings=vecs,
                metadatas=[{"doc_id": c["doc_id"], "source_kind": c["source_kind"], "doc_type": c["doc_type"],
                            "layer": c["layer"], "year": c["year"]} for c in batch],
                documents=[c["text"] for c in batch])
        return len(chunks)
