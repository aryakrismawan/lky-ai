"""Lazily-built application services (one instance per process)."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from app.core.config import Settings, ensure_dirs, get_settings
from app.core.db import Database
from app.services.ingestion.pipeline import IngestionService
from app.services.llm.base import LLMProvider
from app.services.llm.factory import build_llm
from app.services.rag.embeddings import EmbeddingProvider, build_embeddings
from app.services.rag.keyword_index import KeywordIndex
from app.services.rag.retriever import Retriever
from app.services.rag.vector_store import VectorStore

log = logging.getLogger(__name__)


@dataclass
class Services:
    settings: Settings
    db: Database
    embedder: EmbeddingProvider
    store: VectorStore
    keyword: KeywordIndex
    retriever: Retriever
    ingestion: IngestionService
    llm: LLMProvider
    llm_warning: str | None


_services: Services | None = None
_lock = threading.Lock()


def build_services(settings: Settings | None = None, llm: LLMProvider | None = None) -> Services:
    s = settings or get_settings()
    ensure_dirs(s)
    db = Database(s.sqlite_path)
    embedder = build_embeddings(s)
    store = VectorStore(s.chroma_dir, s.collection_name, embedder.model_id)
    keyword = KeywordIndex()
    retriever = Retriever(s, db, embedder, store, keyword)
    retriever.refresh_keyword_index()
    ingestion = IngestionService(s, db, embedder, store)
    warning = None
    if llm is None:
        llm, warning = build_llm(s)
    if store.count() != db.stats()["chunks"]:
        log.warning("Vector store has %d vectors but DB has %d chunks; run `python scripts/ingest.py --reindex`.",
                    store.count(), db.stats()["chunks"])
    return Services(s, db, embedder, store, keyword, retriever, ingestion, llm, warning)


def get_services() -> Services:
    global _services
    if _services is None:
        with _lock:
            if _services is None:
                _services = build_services()
    return _services


def set_services(svc: Services | None) -> None:
    """For tests."""
    global _services
    _services = svc
