import json
from typing import AsyncIterator

import pytest

from app.services.llm.base import LLMError, LLMProvider


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        ev = lines[0].removeprefix("event: ")
        data = json.loads(lines[1].removeprefix("data: "))
        events.append((ev, data))
    return events


class RecordingLLM(LLMProvider):
    """Test double: records what it receives and answers with a fixed, cited text."""

    name = "test-double"
    model = "recording"

    def __init__(self, reply: str = 'Ports created jobs [1]. Bogus cite [9]. "invented words that nobody ever said"'):
        self.reply = reply
        self.calls: list[tuple[str, list[dict]]] = []

    async def stream(self, system: str, messages: list[dict]) -> AsyncIterator[str]:
        self.calls.append((system, messages))
        for i in range(0, len(self.reply), 10):
            yield self.reply[i:i + 10]


class FailingLLM(LLMProvider):
    name = "failing"

    async def stream(self, system, messages):
        raise LLMError("The language model is rate-limited right now.", retryable=True)
        yield ""  # pragma: no cover


@pytest.fixture()
def swap_llm(services):
    original = services.llm

    def _swap(llm):
        services.llm = llm
        return llm

    yield _swap
    services.llm = original


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["knowledge_base"]["chunks"] > 0 and body["llm"]["provider"] == "extractive"


def test_chat_stream_extractive(client):
    r = client.post("/api/chat", json={"question": "Tell me about harbour dredging"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    kinds = [e for e, _ in events]
    assert kinds[0] == "meta" and kinds[-1] == "done" and "token" in kinds
    meta = events[0][1]
    assert meta["sources"] and meta["sources"][0]["doc_id"] == "fx-harbour"
    done = events[-1][1]
    assert "not a generated answer" in done["final_text"]


def test_chat_multiturn_history_and_grounding(client, swap_llm):
    llm = swap_llm(RecordingLLM())
    r1 = client.post("/api/chat/sync", json={"question": "What happened at the harbour?"})
    assert r1.status_code == 200
    res = r1.json()
    cid = res["conversation_id"]
    # grounding: invalid [9] removed, fabricated quote flagged
    assert "[9]" not in res["answer"] and res["grounding"]["invalid_citations_removed"] == [9]
    assert res["grounding"]["unverified_quotes"] == ["invented words that nobody ever said"]
    # sources were retrieved and injected into the prompt (real RAG, not static context)
    system, msgs = llm.calls[-1]
    assert "AI simulation" in system and "SOURCES" in msgs[-1]["content"] and "Harbour" in msgs[-1]["content"]

    r2 = client.post("/api/chat/sync", json={"question": "Why did that matter?", "conversation_id": cid})
    assert r2.status_code == 200
    _, msgs2 = llm.calls[-1]
    assert [m["role"] for m in msgs2] == ["user", "assistant", "user"]
    assert msgs2[0]["content"] == "What happened at the harbour?"  # history without old source blocks
    assert r2.json()["retrieval_query"].startswith("What happened at the harbour?")

    conv = client.get(f"/api/conversations/{cid}").json()
    assert len(conv["messages"]) == 4
    assert conv["messages"][1]["meta"]["sources"]


def test_llm_error_is_reported_gracefully(client, swap_llm):
    swap_llm(FailingLLM())
    r = client.post("/api/chat", json={"question": "harbour?"})
    events = parse_sse(r.text)
    assert events[-1][0] == "error" and "rate-limited" in events[-1][1]["message"]
    r = client.post("/api/chat/sync", json={"question": "harbour?"})
    assert r.status_code == 502


def test_invalid_input(client):
    assert client.post("/api/chat", json={"question": "   "}).status_code == 422
    assert client.post("/api/chat", json={}).status_code == 422
    assert client.post("/api/chat", json={"question": "x" * 5000}).status_code == 413
    assert client.post("/api/chat", json={"question": "hi", "filters": {"year_from": 10}}).status_code == 422


def test_conversation_crud(client):
    c = client.post("/api/conversations", json={"title": "T"}).json()
    assert client.patch(f"/api/conversations/{c['id']}", json={"title": "Renamed"}).json()["title"] == "Renamed"
    assert any(x["id"] == c["id"] for x in client.get("/api/conversations").json())
    assert client.post(f"/api/conversations/{c['id']}/clear").status_code == 200
    assert client.delete(f"/api/conversations/{c['id']}").status_code == 200
    assert client.get(f"/api/conversations/{c['id']}").status_code == 404


def test_search_endpoint_and_documents(client):
    r = client.post("/api/search", json={"query": "orchid hybrids", "top_k": 2, "mode": "keyword"}).json()
    assert r["results"][0]["doc_id"] == "fx-orchids"
    docs = client.get("/api/documents").json()
    assert {"fx-harbour", "fx-schools", "fx-orchids"} <= {d["id"] for d in docs}
    assert "file_path" not in client.get("/api/documents/fx-harbour").json()


def test_upload_security_and_ingestion(client):
    files = {"file": ("note.txt", b"Tramways and ferries connected the islands.", "text/plain")}
    form = {"title": "Fixture: Transport note", "source_kind": "secondary"}
    assert client.post("/api/documents/upload", files=files, data=form).status_code == 401
    hdr = {"X-Admin-Token": "test-admin-token"}
    bad_ext = {"file": ("x.exe", b"MZ...", "application/octet-stream")}
    assert client.post("/api/documents/upload", files=bad_ext, data=form, headers=hdr).status_code == 415
    fake_pdf = {"file": ("x.pdf", b"not a pdf", "application/pdf")}
    assert client.post("/api/documents/upload", files=fake_pdf, data=form, headers=hdr).status_code == 415
    r = client.post("/api/documents/upload", files=files, data=form, headers=hdr)
    assert r.status_code == 200, r.text
    doc_id = r.json()["doc_id"]
    hits = client.post("/api/search", json={"query": "tramways ferries", "mode": "keyword"}).json()["results"]
    assert hits[0]["doc_id"] == doc_id
    assert client.delete(f"/api/documents/{doc_id}", headers=hdr).status_code == 200


def test_rate_limit():
    from app.core.security import RateLimiter

    rl = RateLimiter(per_minute=2)
    assert rl.check("ip")[0] and rl.check("ip")[0]
    ok, retry = rl.check("ip")
    assert not ok and retry > 0
    assert rl.check("other-ip")[0]


def test_missing_api_key_falls_back_to_labelled_extractive(monkeypatch):
    from app.core.config import Settings
    from app.services.llm import factory

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(factory, "_anthropic_credentials_available", lambda s: bool(s.anthropic_api_key))
    llm, warning = factory.build_llm(Settings(llm_provider="anthropic", anthropic_api_key=""))
    assert llm.name == "extractive" and not llm.generates and "ANTHROPIC_API_KEY" in warning

    llm, warning = factory.build_llm(Settings(llm_provider="openai", openai_api_key="", openai_base_url=""))
    assert llm.name == "extractive" and "OPENAI_API_KEY" in warning

    llm, warning = factory.build_llm(Settings(llm_provider="anthropic", anthropic_api_key="sk-test"))
    assert llm.name == "anthropic" and warning is None
