"""Exercises the real Anthropic SDK code path against a local mock server that
speaks the Messages streaming protocol. This verifies the request we build (model,
system caching, thinking/effort, fallbacks beta), stream parsing and error
mapping. It does NOT prove the live API accepts the request; that needs a key."""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.services.llm.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from app.services.llm.base import LLMError

CAPTURED: list[dict] = []


def _sse(stop_reason: str = "end_turn") -> bytes:
    events = [
        ("message_start", {"type": "message_start", "message": {
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 12, "output_tokens": 1}}}),
        ("content_block_start", {"type": "content_block_start", "index": 0,
                                 "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                 "delta": {"type": "text_delta", "text": "Pragmatism "}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                 "delta": {"type": "text_delta", "text": "first [1]."}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                           "usage": {"output_tokens": 6}}),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silence
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        CAPTURED.append({"path": self.path, "headers": dict(self.headers), "body": body})
        key = self.headers.get("x-api-key") or self.headers.get("authorization", "").removeprefix("Bearer ")
        if key == "bad-key":
            payload = json.dumps({"type": "error", "error": {"type": "authentication_error",
                                                             "message": "invalid x-api-key"}}).encode()
            self.send_response(401)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        data = _sse("refusal" if key == "refuse-key" else "end_turn")
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def mock_api():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


async def _collect(p: AnthropicProvider) -> str:
    return "".join([d async for d in p.stream("SYSTEM PROMPT", [{"role": "user", "content": "hi"}])])


def test_stream_request_shape_and_parsing(mock_api, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", mock_api)
    CAPTURED.clear()
    p = AnthropicProvider("test-key", "claude-opus-5-5", 1000, 10, effort="medium", fallbacks="default")
    assert asyncio.run(_collect(p)) == "Pragmatism first [1]."
    req = CAPTURED[-1]
    assert req["path"].startswith("/v1/messages")
    b = req["body"]
    assert b["model"] == "claude-opus-5-5" and b["stream"] is True and b["max_tokens"] == 1000
    assert b["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert b["thinking"] == {"type": "adaptive"} and b["output_config"] == {"effort": "medium"}
    assert b["fallbacks"] == "default"
    assert FALLBACK_BETA in req["headers"].get("anthropic-beta", "")


def test_stream_without_fallbacks_uses_ga_endpoint(mock_api, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", mock_api)
    CAPTURED.clear()
    p = AnthropicProvider("test-key", "claude-opus-5-5", 1000, 10, fallbacks="off")
    asyncio.run(_collect(p))
    req = CAPTURED[-1]
    assert "fallbacks" not in req["body"] and "anthropic-beta" not in {k.lower() for k in req["headers"]}


def test_refusal_and_auth_error(mock_api, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", mock_api)
    out = asyncio.run(_collect(AnthropicProvider("refuse-key", "claude-opus-5-5", 100, 10)))
    assert "declined" in out
    with pytest.raises(LLMError) as e:
        asyncio.run(_collect(AnthropicProvider("bad-key", "claude-opus-5-5", 100, 10)))
    assert "ANTHROPIC_API_KEY" in e.value.user_message


def test_trusted_proxy_client_ip(monkeypatch):
    from types import SimpleNamespace

    from app.core import security

    req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={"x-forwarded-for": "203.0.113.9, 10.0.0.1"})
    assert security.client_ip(req) == "203.0.113.9"
    spoof = SimpleNamespace(client=SimpleNamespace(host="198.51.100.7"), headers={"x-forwarded-for": "1.2.3.4"})
    assert security.client_ip(spoof) == "198.51.100.7"  # untrusted peer cannot spoof
