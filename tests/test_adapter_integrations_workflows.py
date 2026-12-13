"""RED-first unit and live loopback HTTP tests for PR-12a outbound adapters (Spec 036)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from alos.adapters.outbound import llm as llm_mod


@pytest.mark.mocked
def test_ollama_adapter_mock_and_validation() -> None:
    """Verify OllamaLLMAdapter mock & validation paths."""
    bot = llm_mod.OllamaLLMAdapter(model="ollama/qwen2.5:7b", mock_mode=True)
    assert "hi" in bot.generate("hi")["response"]
    assert "yo" in bot.chat([{"role": "user", "content": "yo"}]).content
    with pytest.raises(ValueError, match="http"):
        llm_mod.OllamaLLMAdapter(base_url="file:///x")  # hygiene: allow


class _LoopbackHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        body: dict[str, Any] = json.loads(raw.decode("utf-8")) if raw else {}
        key = self.headers.get("X-N8N-API-KEY", "")
        routes: dict[str, tuple[int, dict[str, Any]]] = {
            "/webhook/wf-fail": (500, {"error": "upstream failure"}),
            "/api/generate": (200, {"model": body.get("model", ""), "response": "live-gen"}),
            "/api/chat": (
                200,
                {"model": body.get("model", ""), "message": {"content": "live-chat"}},
            ),
        }
        code, out = routes.get(self.path, (200, {"execution_id": "e1", "key": key, "echo": body}))
        data = json.dumps(out).encode("utf-8")
        self.send_response(code)
        for h, v in (("Content-Type", "application/json"), ("Content-Length", str(len(data)))):
            self.send_header(h, v)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.mark.live
def test_live_loopback_http_ollama_adapter() -> None:
    """Verify OllamaLLMAdapter over live loopback HTTPServer."""
    srv = HTTPServer(("127.0.0.1", 0), _LoopbackHandler)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        bot = llm_mod.OllamaLLMAdapter(base_url=base, model="qwen2.5:7b", mock_mode=False)
        assert bot.generate("hi", system="brief")["response"] == "live-gen"
        assert bot.chat([{"role": "user", "content": "hi"}]).content == "live-chat"
        with pytest.raises(RuntimeError, match="Ollama HTTP 500"):
            bot._call("/webhook/wf-fail", {"model": "x"})
    finally:
        srv.shutdown()
        srv.server_close()
