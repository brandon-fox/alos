"""The daemon reads ``<ALOS_HOME>/alos.env`` at startup (2026-12-12 live finding).

Spec: specs/037-portable-runtime (RuntimePaths.env_file: "Optional env file read at startup")
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from alos.runtime import DEFAULT_ENV_TEMPLATE, RuntimePaths, load_env_file
from alos.swarm import queue

_KEYS = ("ALOS_OLLAMA_MODEL", "ALOS_MOCK_MODE", "ALOS_EMPTY_X", "ALOS_QUOTED_X")


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _KEYS:
        monkeypatch.delenv(key, raising=False)


def _write(home: Path, text: str) -> Path:
    home.mkdir(parents=True, exist_ok=True)
    path = home / "alos.env"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_env_file_sets_missing_keys_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(
        tmp_path,
        '# comment\n\nALOS_OLLAMA_MODEL=gemma4:12b\nexport ALOS_QUOTED_X="a b"\n'
        "ALOS_MOCK_MODE=false\nnot a pair\nALOS_EMPTY_X=\n",
    )
    monkeypatch.setenv("ALOS_MOCK_MODE", "true")
    loaded = load_env_file(path)
    assert os.environ["ALOS_OLLAMA_MODEL"] == "gemma4:12b"
    assert os.environ["ALOS_QUOTED_X"] == "a b"
    assert os.environ["ALOS_MOCK_MODE"] == "true"  # the process env wins
    assert os.environ["ALOS_EMPTY_X"] == ""
    assert loaded == ["ALOS_OLLAMA_MODEL", "ALOS_QUOTED_X", "ALOS_EMPTY_X"]


def test_load_env_file_missing_file_is_a_no_op(tmp_path: Path) -> None:
    assert load_env_file(tmp_path / "absent.env") == []


def test_cli_loads_home_env_file(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _write(home, "ALOS_OLLAMA_MODEL=gemma4:12b\n")
    assert queue.main(["--home", str(home), "jobs", "--limit", "1"]) == 0
    assert os.environ["ALOS_OLLAMA_MODEL"] == "gemma4:12b"
    assert RuntimePaths.resolve(home).env_file.exists()


def test_env_template_does_not_shadow_container_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ALOS_OLLAMA_BASE_URL", raising=False)
    monkeypatch.setenv("ALOS_SWARM_OLLAMA", "http://host.docker.internal:11434")
    env_file = tmp_path / "alos.env"
    env_file.write_text(DEFAULT_ENV_TEMPLATE, encoding="utf-8")
    load_env_file(env_file)
    assert "ALOS_OLLAMA_BASE_URL" not in os.environ
    assert "# ALOS_OLLAMA_BASE_URL=" in DEFAULT_ENV_TEMPLATE
