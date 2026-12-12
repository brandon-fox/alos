"""Regression tests for live-eval findings on the spec 040 planner (2026-12-11).

Spec: specs/040-local-model-brain/spec.md (FR-4007, FR-4009, SC-001)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from alos.application.use_cases.plan_action import _SCHEMA
from alos.config.settings import ALOSSettings

_ENV = ("ALOS_OLLAMA_MODEL", "OLLAMA_MODEL", "ALOS_OLLAMA_EMBED_MODEL", "OLLAMA_EMBED_MODEL")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # no stray .env file in the working directory
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)


def test_prefixed_ollama_env_is_honored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALOS_OLLAMA_MODEL", "qwen3-coder:30b")
    monkeypatch.setenv("ALOS_OLLAMA_EMBED_MODEL", "embed-x")
    cfg = ALOSSettings()
    assert cfg.ollama_model == "qwen3-coder:30b"
    assert cfg.ollama_embed_model == "embed-x"


def test_prefixed_env_wins_and_unprefixed_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_MODEL", "legacy")
    assert ALOSSettings().ollama_model == "legacy"
    monkeypatch.setenv("ALOS_OLLAMA_MODEL", "prefixed")
    assert ALOSSettings().ollama_model == "prefixed"


def test_explicit_env_names_are_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALOS_HOME", "alos-home-x")
    monkeypatch.setenv("ALOS_SWARM_OLLAMA", "http://gpu:11434")
    cfg = ALOSSettings()
    assert cfg.alos_home == "alos-home-x"
    assert cfg.swarm_ollama_host == "http://gpu:11434"


def test_planner_schema_requires_action_type_on_every_action() -> None:
    defs = _SCHEMA["$defs"]
    assert defs
    for name, member in defs.items():
        assert "action_type" in member.get("required", []), name


def test_bootstrap_imports_cold() -> None:
    proc = subprocess.run(
        [sys.executable, "-c", "import alos.config.bootstrap"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
