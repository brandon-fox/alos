"""Architect-tier jobs never degrade to a coder-small model (2026-12-12 live finding).

On the workstation the 30b primary OOMs and commit memory is tight, so the old fallback
chain quietly ran architect code reviews on qwen2.5-coder:7b and marked them succeeded.
"""

from __future__ import annotations

import pytest

from alos.adapters.outbound.llm.ollama_host import classify_warm_failure
from alos.runtime import allocate_free_port
from alos.swarm.dispatcher import Ollama
from alos.swarm.governor import DEFAULT_MODEL_TIERS, ModelSpinner, ModelTierSpec

_SIZES_MB = {
    "qwen3-coder:30b": 18000,
    "gemma4:12b": 8000,
    "qwen2.5-coder:7b-instruct": 4700,
    "qwen2.5-coder:3b": 1900,
}


class _OomSpinner(ModelSpinner):
    """Every model at or above 12b fails to warm with a CUDA OOM."""

    def __init__(self) -> None:
        super().__init__(port=allocate_free_port(), tiers=dict(DEFAULT_MODEL_TIERS))
        self.warmed: list[str] = []

    def _unload_stock_server(self) -> None:
        return None

    def _query_stock_model_sizes_mb(self) -> dict[str, int]:
        return dict(_SIZES_MB)

    def _needs_server_restart(self, spec: ModelTierSpec) -> bool:
        return True

    def _stop_process_tree(self) -> bool:
        return True

    def _spawn_server(self, spec: ModelTierSpec) -> Ollama:
        return Ollama(self.host)

    def _warm_model(self, client: Ollama, spec: ModelTierSpec) -> str | None:
        self.warmed.append(spec.model)
        if _SIZES_MB.get(spec.model, 0) >= 8000:
            return classify_warm_failure(500, "cudaMalloc failed: out of memory")
        return None


def test_architect_fails_instead_of_running_on_a_small_coder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("alos.swarm.governor.query_win32_free_commit_mb", lambda: 64000)
    spinner = _OomSpinner()
    with pytest.raises(RuntimeError, match="OOM"):
        spinner.ensure_tier("architect")
    assert set(spinner.warmed) <= {"qwen3-coder:30b", "gemma4:12b"}
    assert "gemma4:12b" in spinner.warmed
