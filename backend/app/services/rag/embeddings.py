"""Pluggable embedding providers.

- local : fastembed (ONNX Runtime, CPU, no API key). Default BAAI/bge-small-en-v1.5.
- openai: OpenAI embeddings API (OPENAI_API_KEY).
- hash  : deterministic feature-hashing embedding. NOT semantic; used only in
          unit tests so they run fast and offline.
"""
from __future__ import annotations

import hashlib
import logging
import re
from abc import ABC, abstractmethod

import numpy as np

from app.core.config import Settings

log = logging.getLogger(__name__)


class EmbeddingProvider(ABC):
    name: str = "base"

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    @abstractmethod
    def embed_query(self, text: str) -> list[float]: ...

    @property
    def model_id(self) -> str:
        return self.name


class LocalEmbeddings(EmbeddingProvider):
    name = "local"
    # bge models recommend this instruction prefix for retrieval queries
    _QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model: str, cache_dir: str | None = None):
        from fastembed import TextEmbedding

        log.info("Loading local embedding model %s (first run downloads ~130MB)", model)
        self._model_name = model
        self._model = TextEmbedding(model_name=model, cache_dir=cache_dir)

    @property
    def model_id(self) -> str:
        return f"local:{self._model_name}"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts, batch_size=32)]

    def embed_query(self, text: str) -> list[float]:
        prefix = self._QUERY_PREFIX if "bge" in self._model_name.lower() else ""
        return next(iter(self._model.embed([prefix + text]))).tolist()


class OpenAIEmbeddings(EmbeddingProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str = ""):
        if not api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=openai requires OPENAI_API_KEY")
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, base_url=base_url or None)
        self._model = model

    @property
    def model_id(self) -> str:
        return f"openai:{self._model}"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            resp = self._client.embeddings.create(model=self._model, input=texts[i:i + 64])
            out.extend(d.embedding for d in resp.data)
        return out

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class HashEmbeddings(EmbeddingProvider):
    """Deterministic bag-of-words hashing. Test-only; it has no semantic understanding."""

    name = "hash"

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        v = np.zeros(self.dim, dtype=np.float32)
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        n = np.linalg.norm(v)
        return (v / n if n else v).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def build_embeddings(s: Settings) -> EmbeddingProvider:
    if s.embedding_provider == "openai":
        return OpenAIEmbeddings(s.openai_api_key, s.openai_embedding_model, s.openai_base_url)
    if s.embedding_provider == "hash":
        return HashEmbeddings()
    return LocalEmbeddings(s.local_embedding_model, cache_dir=str(s.model_cache_dir))
