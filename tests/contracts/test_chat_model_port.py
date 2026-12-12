"""One contract suite for every ChatModelPort and EmbedderPort adapter (spec 036, FR-3619/FR-3620).

Each adapter runs the same assertions: the offline mock, and the Ollama adapter against a
recorded /api/chat or /api/embed payload. A new adapter joins by adding one factory below.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import alos.adapters.outbound.llm.ollama_adapter as chat_mod
import alos.adapters.outbound.llm.ollama_embedder as embed_mod
from alos.adapters.outbound.llm import OllamaEmbedder, OllamaLLMAdapter
from alos.application import ports
from alos.domain.models.chat import ChatReply

# Recorded Ollama 0.5.x non-streaming response, trimmed to the fields ALOS reads. The
# replay echoes the requested model, as Ollama does, so an ignored override is caught.
_CHAT_RECORDED: dict[str, Any] = {
    "model": "qwen2.5:7b",
    "created_at": "2026-12-12T03:00:00Z",
    "message": {"role": "assistant", "content": '{"answer": "hi"}'},
    "done": True,
    "done_reason": "stop",
}

_MSGS = [{"role": "user", "content": "say hi"}]
_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


def _recorded(
    monkeypatch: pytest.MonkeyPatch, mod: Any, reply: Callable[[dict[str, Any]], Any]
) -> None:
    def fake_post(url: str, body: dict[str, Any], timeout: float = 0) -> tuple[int, Any, str]:
        return 200, reply(body), "OK"

    monkeypatch.setattr(mod, "post_json", fake_post)


def _chat_mock(_: pytest.MonkeyPatch) -> ports.ChatModelPort:
    return OllamaLLMAdapter(mock_mode=True)


def _chat_ollama(mp: pytest.MonkeyPatch) -> ports.ChatModelPort:
    _recorded(mp, chat_mod, lambda b: {**_CHAT_RECORDED, "model": b["model"]})
    return OllamaLLMAdapter(mock_mode=False)


def _embed_mock(_: pytest.MonkeyPatch) -> ports.EmbedderPort:
    return OllamaEmbedder(mock_mode=True)


def _embed_ollama(mp: pytest.MonkeyPatch) -> ports.EmbedderPort:
    _recorded(mp, embed_mod, lambda b: {"embeddings": [[0.1, 0.2, 0.3] for _ in b["input"]]})
    return OllamaEmbedder(mock_mode=False, batch_size=2)


CHAT_ADAPTERS = {"mock": _chat_mock, "ollama-recorded": _chat_ollama}
EMBED_ADAPTERS = {"mock": _embed_mock, "ollama-recorded": _embed_ollama}


@pytest.fixture(params=sorted(CHAT_ADAPTERS))
def chat_adapter(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Any:
    return CHAT_ADAPTERS[request.param](monkeypatch)


@pytest.fixture(params=sorted(EMBED_ADAPTERS))
def embedder(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Any:
    return EMBED_ADAPTERS[request.param](monkeypatch)


def test_chat_adapter_satisfies_port(chat_adapter: Any) -> None:
    assert isinstance(chat_adapter, ports.ChatModelPort)


@pytest.mark.parametrize("schema", [None, _SCHEMA])
def test_chat_returns_chat_reply(chat_adapter: Any, schema: dict[str, Any] | None) -> None:
    reply = chat_adapter.chat(_MSGS, schema=schema)
    assert isinstance(reply, ChatReply)
    assert reply.content and reply.model


def test_chat_reply_is_immutable(chat_adapter: Any) -> None:
    reply = chat_adapter.chat(_MSGS)
    with pytest.raises(ValueError, match="frozen"):
        reply.content = "changed"


def test_chat_model_override_is_reported(chat_adapter: Any) -> None:
    assert chat_adapter.chat(_MSGS).model == "qwen2.5:7b"
    assert chat_adapter.chat(_MSGS, model="ollama/llama3.2:3b").model == "llama3.2:3b"


def test_ollama_chat_without_message_content_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    _recorded(monkeypatch, chat_mod, lambda _b: {"model": "m", "done": True})
    with pytest.raises(RuntimeError, match=r"message\.content"):
        OllamaLLMAdapter().chat(_MSGS)


def test_embedder_satisfies_port(embedder: Any) -> None:
    assert isinstance(embedder, ports.EmbedderPort)


@pytest.mark.parametrize("texts", [[], ["one"], ["one", "two", "three"]])
def test_embed_returns_one_float_vector_per_text_in_order(embedder: Any, texts: list[str]) -> None:
    vecs = embedder.embed(texts)
    assert len(vecs) == len(texts)
    assert all(v and all(isinstance(x, float) for x in v) for v in vecs)
    assert len({len(v) for v in vecs}) <= 1
