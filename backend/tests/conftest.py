"""Test configuration.

Tests run fully offline against an isolated temp data dir, using the
deterministic `hash` embedding provider and test-double LLM providers. Fixture
documents are neutral synthetic text (not attributed to any real person).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

import pytest

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)

_TMP = Path(tempfile.mkdtemp(prefix="lkyai-test-"))
os.environ.update({
    "ENVIRONMENT": "test",
    "DATA_DIR": str(_TMP),
    "SQLITE_PATH": str(_TMP / "test.db"),
    "CHROMA_DIR": str(_TMP / "chroma"),
    "EMBEDDING_PROVIDER": "hash",
    "LLM_PROVIDER": "extractive",
    "ADMIN_API_KEY": "test-admin-token",
    "RATE_LIMIT_PER_MINUTE": "1000",
    "MIN_RELEVANCE": "0.05",
    "USE_RERANKER": "false",
    "WEB_SEARCH_PROVIDER": "none",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

FIXTURE_DOCS = {
    "harbour.txt": (
        {"id": "fx-harbour", "title": "Fixture: Harbour Logistics Report", "date": "1970-05-01",
         "doc_type": "report", "source_kind": "primary"},
        "== Port operations ==\nThe harbour handled container shipping and entrepot trade. Efficient port operations "
        "attracted shipping lines and created jobs for dock workers.\n\n== Dredging ==\nDredging deepened the channel "
        "so that larger container vessels could berth at the wharves.",
    ),
    "schools.txt": (
        {"id": "fx-schools", "title": "Fixture: Bilingual Schools Survey", "date": "1985-03-02",
         "doc_type": "article", "source_kind": "secondary"},
        "== Curriculum ==\nThe survey describes bilingual education, where pupils learn English plus a mother tongue. "
        "Teachers reported that examinations and streaming shaped the curriculum.",
    ),
    "orchids.txt": (
        {"id": "fx-orchids", "title": "Fixture: Orchid Garden Notes", "date": "2001-07-07",
         "doc_type": "other", "source_kind": "secondary"},
        "Orchid hybrids were cultivated in the botanic garden greenhouse. Gardeners recorded humidity, "
        "pollination and flowering seasons for each orchid hybrid.",
    ),
}


@pytest.fixture(scope="session")
def corpus_dir() -> Path:
    d = _TMP / "raw" / "fixtures"
    d.mkdir(parents=True, exist_ok=True)
    for name, (meta, text) in FIXTURE_DOCS.items():
        (d / name).write_text(text, encoding="utf-8")
        (d / f"{name}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return d


@pytest.fixture(scope="session")
def services(corpus_dir):
    from app.core.config import get_settings
    from app.core.container import build_services, set_services

    get_settings.cache_clear()
    svc = build_services(get_settings())
    svc.ingestion.ingest_directory(corpus_dir, force=True)
    svc.retriever.refresh_keyword_index()
    set_services(svc)
    yield svc
    set_services(None)
    svc.db.close()


@pytest.fixture()
def client(services):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
