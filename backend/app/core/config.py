"""Application configuration, loaded from environment variables / .env.

All secrets (API keys) live only here on the backend and are never sent to the
frontend.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- App ----
    app_name: str = "Lee Kuan Yew AI"
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    # Token required for document upload / re-ingestion endpoints. Empty = admin endpoints disabled.
    admin_api_key: str = ""

    # ---- Storage ----
    data_dir: Path = BACKEND_DIR / "data"
    sqlite_path: Path = BACKEND_DIR / "data" / "app.db"
    chroma_dir: Path = BACKEND_DIR / "data" / "chroma"
    collection_name: str = "lky_corpus"
    model_cache_dir: Path = BACKEND_DIR / "data" / "models"  # downloaded ONNX embedding/reranker models

    # ---- LLM ----
    # anthropic | openai | extractive (no LLM: returns retrieved evidence only)
    llm_provider: Literal["anthropic", "openai", "extractive"] = "anthropic"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"
    # Effort for Claude adaptive thinking: low | medium | high | xhigh | max
    anthropic_effort: str = "medium"
    # "default" enables server-side refusal fallbacks; "off" disables them.
    anthropic_fallbacks: str = "default"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    # Set to use any OpenAI-compatible server (Ollama, vLLM, OpenRouter, Groq ...)
    openai_base_url: str = ""
    llm_max_tokens: int = 4000
    llm_timeout_s: float = 120.0
    history_turns: int = 6  # previous user/assistant pairs sent to the LLM

    # ---- Embeddings ----
    # local (fastembed ONNX, no key) | openai | hash (deterministic, tests only)
    embedding_provider: Literal["local", "openai", "hash"] = "local"
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"
    openai_embedding_model: str = "text-embedding-3-small"

    # ---- Chunking (tokens are approximated as ~0.75 words each) ----
    chunk_size_tokens: int = 600
    chunk_overlap_tokens: int = 120

    # ---- Retrieval ----
    retrieval_mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"
    top_k: int = 6
    candidate_k: int = 30  # candidates fetched from each retriever before fusion
    rrf_k: int = 60
    keyword_weight: float = 1.0  # weight of BM25 ranks relative to semantic ranks in RRF
    max_chunks_per_doc: int = 2
    primary_boost: float = 1.0  # >1 favours primary sources (his own words) in fusion
    use_reranker: bool = False
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    # Minimum cosine similarity of the best semantic hit before we flag "insufficient evidence".
    min_relevance: float = 0.55

    # ---- Contemporary layer (optional live web search) ----
    web_search_provider: Literal["none", "tavily"] = "none"
    tavily_api_key: str = ""

    # ---- Safety / limits ----
    max_question_chars: int = 4000
    max_upload_mb: int = 20
    rate_limit_per_minute: int = 20
    # Peers whose X-Forwarded-For header is trusted (the Next.js proxy).
    trusted_proxies: str = "127.0.0.1,::1"
    allowed_upload_ext: str = ".pdf,.txt,.md,.html,.htm,.docx"

    @property
    def trusted_proxy_set(self) -> set[str]:
        return {p.strip() for p in self.trusted_proxies.split(",") if p.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_ext_set(self) -> set[str]:
        return {e.strip().lower() for e in self.allowed_upload_ext.split(",") if e.strip()}

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def sources_dir(self) -> Path:
        return self.data_dir / "sources"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def ensure_dirs(s: Settings | None = None) -> None:
    s = s or get_settings()
    for p in (s.data_dir, s.raw_dir, s.sources_dir, s.chroma_dir, s.sqlite_path.parent):
        Path(p).mkdir(parents=True, exist_ok=True)
