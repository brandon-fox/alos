"""Spec 032 FR-004a: shared server mode and the ALOS_OLLAMA_KEEP_ALIVE lease.

No test here needs Ollama, a GPU or the network.
"""

from __future__ import annotations

from typing import Any

import pytest

from alos.adapters.outbound.llm import ollama_host
from alos.adapters.outbound.llm.ollama_host import OllamaHost, default_keep_alive
from alos.swarm import governor
from alos.swarm.governor import ModelSpinner


class RecordingHost(OllamaHost):
    """OllamaHost whose transport records calls; ``down`` makes every call fail."""

    def __init__(self, down: bool = False) -> None:
        super().__init__("http://127.0.0.1:1")
        self.down = down
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    def call(
        self, path: str, body: dict[str, Any] | None = None, timeout: float = 10.0
    ) -> dict[str, Any]:
        if self.down:
            raise OSError("connection refused")
        self.calls.append((path, body))
        return {"version": "0.0.0"} if path == "/api/version" else {}


def _no_spawn(*_: Any, **__: Any) -> Any:
    raise AssertionError("shared mode must not start an Ollama server")


@pytest.fixture
def shared_spinner(monkeypatch: pytest.MonkeyPatch) -> tuple[ModelSpinner, RecordingHost]:
    monkeypatch.setenv("ALOS_OLLAMA_SHARED_SERVER", "1")
    monkeypatch.setenv("ALOS_OLLAMA_KEEP_ALIVE", "3m")
    monkeypatch.setattr(governor, "serve", _no_spawn)
    monkeypatch.setattr(governor, "query_win32_free_commit_mb", lambda: None)
    spinner = ModelSpinner(port=1)
    host = RecordingHost()
    spinner._stock = spinner._managed = host
    return spinner, host


def test_shared_mode_warms_without_a_second_server(
    shared_spinner: tuple[ModelSpinner, RecordingHost],
) -> None:
    """Scenario: Shared server mode warms models without a second server."""
    spinner, host = shared_spinner
    assert spinner.shared is True
    client = spinner.ensure_tier("fast_coder")
    assert client is host
    assert spinner.managed_pids() == set()
    warm = [body for path, body in host.calls if path == "/api/generate" and body]
    assert warm and warm[-1]["keep_alive"] == "3m"
    before = len(host.calls)
    assert spinner.ensure_tier("fast_coder") is host
    assert len(host.calls) == before  # same tier stays warm: no reload


def test_shared_mode_fails_the_epoch_when_the_server_is_down(
    shared_spinner: tuple[ModelSpinner, RecordingHost],
) -> None:
    """Scenario: Shared server mode fails the epoch when the server is down."""
    spinner, _ = shared_spinner
    spinner._stock = spinner._managed = RecordingHost(down=True)
    with pytest.raises(RuntimeError, match="shared Ollama server not answering"):
        spinner.ensure_tier("fast_coder")


def test_shared_mode_refresh_and_eviction_use_the_shared_server(
    shared_spinner: tuple[ModelSpinner, RecordingHost],
) -> None:
    spinner, host = shared_spinner
    spinner.ensure_tier("reasoner")
    model = spinner.active_model
    assert spinner.refresh_keep_alive() is True
    assert ("/api/generate", {"model": model, "keep_alive": "3m", "prompt": ""}) in host.calls
    spinner.evict_all()
    assert ("/api/generate", {"model": model, "keep_alive": 0}) in host.calls
    assert spinner.active_tier is None


def test_keep_alive_defaults_to_ten_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALOS_OLLAMA_KEEP_ALIVE", raising=False)
    monkeypatch.delenv("ALOS_OLLAMA_SHARED_SERVER", raising=False)
    assert default_keep_alive() == "10m"
    assert ollama_host.shared_server_enabled() is False
    assert ModelSpinner(port=1).shared is False


def test_keep_alive_setting_reaches_generate_and_embed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALOS_OLLAMA_KEEP_ALIVE", "2m")
    host = RecordingHost()
    host.generate("m", "hi", options={}, timeout=1.0)
    host.embed("e", "hi", timeout=1.0)
    host.generate("m", "hi", options={}, timeout=1.0, keep_alive="1h")
    bodies = [body or {} for _, body in host.calls]
    assert [b["keep_alive"] for b in bodies] == ["2m", "2m", "1h"]
