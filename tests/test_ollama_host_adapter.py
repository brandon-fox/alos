"""The swarm's Ollama adapter and ports (spec 029, "Inference through ports").

No test here needs Ollama, a GPU or the network.
"""

from __future__ import annotations

import subprocess
import sys
import warnings
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from alos.adapters.outbound.llm import ollama_host
from alos.adapters.outbound.llm.ollama_host import (
    OllamaHost,
    classify_warm_failure,
    resolve_base_url,
)
from alos.application.ports.swarm import AgentRunnerPort, InferencePort, ModelHostPort
from alos.domain.inference import JobResult

REPO = Path(__file__).resolve().parent.parent


class RecordingHost(OllamaHost):
    """OllamaHost whose transport records calls instead of opening sockets."""

    def __init__(self, replies: dict[str, dict[str, Any]] | None = None) -> None:
        super().__init__("http://127.0.0.1:1")
        self.replies = replies or {}
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    def call(
        self, path: str, body: dict[str, Any] | None = None, timeout: float = 10.0
    ) -> dict[str, Any]:
        self.calls.append((path, body))
        return dict(self.replies.get(path, {}))


class FakeRunner:
    def run(self, task: Mapping[str, Any]) -> JobResult:
        return JobResult("done", "fake", "stop")


def test_ollama_adapter_maps_vendor_fields_to_job_result() -> None:
    host = RecordingHost(
        {
            "/api/generate": {
                "response": "ok",
                "done_reason": "stop",
                "prompt_eval_count": 5,
                "eval_count": 2,
                "thinking": "hmm",
                "eval_duration": 1_250_000_000,
            }
        }
    )
    reply = host.generate("m", "p", options={"num_predict": 8}, timeout=1.0, think=False)
    assert reply == JobResult(
        "ok", "m", "stop", tokens_in=5, tokens_out=2, thinking="hmm", answer_ms=1250.0
    )
    path, body = host.calls[0]
    assert path == "/api/generate"
    assert body == {
        "model": "m",
        "prompt": "p",
        "stream": False,
        "keep_alive": "10m",
        "options": {"num_predict": 8},
        "think": False,
    }


def test_ollama_host_satisfies_the_swarm_ports() -> None:
    host = OllamaHost("http://127.0.0.1:1")
    assert isinstance(host, InferencePort)
    assert isinstance(host, ModelHostPort)
    assert isinstance(FakeRunner(), AgentRunnerPort)


def test_warm_classifies_missing_and_oom_and_raises_on_other_errors() -> None:
    assert classify_warm_failure(404, "x").startswith("MISSING_MODEL:")
    assert classify_warm_failure(500, "CUDA out of memory") == "CUDA out of memory"
    with pytest.raises(RuntimeError, match="HTTP 500"):
        classify_warm_failure(500, "boom")


def test_lifecycle_calls_pick_the_embed_endpoint_for_embedding_models() -> None:
    host = RecordingHost({"/api/embed": {"embeddings": [[0.1, 0.2]], "prompt_eval_count": 1}})
    assert host.warm("nomic", embedding=True, keep_alive="5m", num_ctx=8) is None
    host.keep_warm("nomic", embedding=True)
    host.unload("nomic", embedding=True)
    assert host.embed("nomic", "t", timeout=1.0).embedding_dim == 2
    assert [p for p, _ in host.calls] == ["/api/embed"] * 4
    assert host.calls[1][1] == {"model": "nomic", "keep_alive": "10m", "input": ""}


def test_serve_sets_slots_and_kv_cache_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(ollama_host.subprocess, "Popen", lambda cmd, **kw: seen.update(kw))
    ollama_host.serve(11435, 4, kv_cache_type="q8_0")
    env = seen["env"]
    assert env["OLLAMA_HOST"] == "127.0.0.1:11435"
    assert env["OLLAMA_NUM_PARALLEL"] == "4"
    assert env["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert env["OLLAMA_FLASH_ATTENTION"] == "1"


def test_ollama_base_url_wins_and_the_old_name_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALOS_SWARM_OLLAMA", raising=False)
    monkeypatch.setenv("ALOS_OLLAMA_BASE_URL", "http://box:11434")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert resolve_base_url() == "http://box:11434"
        assert OllamaHost().host == "http://box:11434"
    monkeypatch.delenv("ALOS_OLLAMA_BASE_URL")
    monkeypatch.setenv("ALOS_SWARM_OLLAMA", "http://old:11434")
    with pytest.warns(FutureWarning, match="ALOS_OLLAMA_BASE_URL"):
        assert resolve_base_url() == "http://old:11434"
    monkeypatch.setenv("ALOS_OLLAMA_BASE_URL", "http://new:11434")
    with pytest.warns(FutureWarning):
        assert resolve_base_url() == "http://new:11434"


def test_adapter_imports_without_pydantic() -> None:
    """Spec 029 plan: the dispatcher runs where the full ALOS environment is not installed."""
    code = (
        "import sys; sys.modules['pydantic'] = None; import alos.adapters.outbound.llm.ollama_host"
    )
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr
