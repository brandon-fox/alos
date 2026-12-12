"""Spec 029 "Inference through ports": the swarm calls models and agents only through ports.

No test here needs Ollama, a GPU or the network.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import warnings
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from alos.adapters.outbound.llm.ollama_host import OllamaHost, resolve_base_url
from alos.db.session import DatabaseManager
from alos.domain.inference import JobResult
from alos.swarm.governor import DEFAULT_MODEL_TIERS, HostGovernor, ModelSpinner
from alos.swarm.queue import (
    ComputeRuntimeLoop,
    LeasedJob,
    StickyEpochQueue,
    default_prompt_executor,
)
from alos.swarm.sensors import ScriptedSensor

REPO = Path(__file__).resolve().parent.parent
SWARM = REPO / "alos" / "swarm"


class FakeInference:
    """An InferencePort that is not Ollama: proves the executor needs only the port."""

    def __init__(self) -> None:
        self.generated: list[tuple[str, str]] = []

    def loaded(self, timeout: float = 10.0) -> list[dict[str, Any]]:
        return [{"name": "gemma4:12b", "context_length": 4096}]

    def generate(self, model: str, prompt: str, **kw: Any) -> JobResult:
        self.generated.append((model, prompt))
        return JobResult("an answer", model, "stop", tokens_in=10, tokens_out=3, answer_ms=300.0)

    def embed(self, model: str, text: str, **kw: Any) -> JobResult:
        return JobResult("", model, "stop", tokens_in=2, embedding_dim=768)


class FakeRunner:
    """AgentRunnerPort registered for class "agent" without touching alos/swarm."""

    def __init__(self) -> None:
        self.tasks: list[Mapping[str, Any]] = []

    def run(self, task: Mapping[str, Any]) -> JobResult:
        self.tasks.append(task)
        return JobResult("patched 2 files", "goose-fake", "stop", tokens_out=42)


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


def _swarm_sources() -> dict[str, str]:
    return {str(p.relative_to(REPO)): p.read_text(encoding="utf-8") for p in SWARM.rglob("*.py")}


def test_generation_goes_through_one_port() -> None:
    """Scenario: Generation goes through one port."""
    leaks = [f for f, text in _swarm_sources().items() if "/api/" in text or "urllib" in text]
    assert leaks == []
    job = LeasedJob("j1", "alos", "prose", "prose", 50, False, False, {"prompt": "hi"}, None,
                    "leased", 1, 2)  # fmt: skip
    fake = FakeInference()
    res = default_prompt_executor(job, fake, threading.Event())  # type: ignore[arg-type]
    assert fake.generated == [("gemma4:12b", "hi")]
    assert res["response"] == "an answer"
    assert res["eval_count"] == 3
    assert res["trace"]["prompt_tokens"] == 10
    assert res["trace"]["tokens_per_s"] == 10.0


def test_model_lifecycle_is_a_separate_port() -> None:
    """Scenario: Model lifecycle is a separate port."""
    source = (SWARM / "governor.py").read_text(encoding="utf-8")
    assert "http://" not in source
    assert "OLLAMA_" not in source
    spinner = ModelSpinner(port=1)
    managed = RecordingHost()
    stock = RecordingHost({"/api/ps": {"models": [{"name": "llama3.2:latest"}]}})
    spinner._managed, spinner._stock = managed, stock
    spinner._active_spec = DEFAULT_MODEL_TIERS["fast_coder"]
    gov = HostGovernor(sensor=ScriptedSensor(), spinner=spinner)
    gov.spinner.evict_all()
    model = DEFAULT_MODEL_TIERS["fast_coder"].model
    assert managed.calls == [("/api/generate", {"model": model, "keep_alive": 0})]
    assert ("/api/generate", {"model": "llama3.2:latest", "keep_alive": 0}) in stock.calls
    assert spinner.active_tier is None


def test_a_new_runner_needs_no_swarm_edit(tmp_path: Path) -> None:
    """Scenario: A new runner needs no swarm edit."""
    db = DatabaseManager(db_url=f"sqlite:///{tmp_path / 'queue.db'}")
    db.create_all_tables()
    queue = StickyEpochQueue(db=db)
    queue.enqueue("a1", "alos", "agent", "fast_coder", payload={"task": "fix lint"})
    spinner = MagicMock(spec=ModelSpinner)
    spinner.active_tier = None
    runner = FakeRunner()
    gov = HostGovernor(sensor=ScriptedSensor(), spinner=spinner)
    loop = ComputeRuntimeLoop(governor=gov, queue=queue, runners={"agent": runner})
    executor = MagicMock()
    tick = loop.run_once(executor)
    assert tick.outcome == "completed"
    assert [t["payload"] for t in runner.tasks] == [{"task": "fix lint"}]
    assert runner.tasks[0]["workflow_type"] == "agent"
    executor.assert_not_called()
    spinner.ensure_tier.assert_not_called()


def test_one_setting_names_the_ollama_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: One setting names the Ollama host."""
    monkeypatch.delenv("ALOS_SWARM_OLLAMA", raising=False)
    monkeypatch.setenv("ALOS_OLLAMA_BASE_URL", "http://box:11434")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert resolve_base_url() == "http://box:11434"
        assert OllamaHost().host == "http://box:11434"
        assert ModelSpinner(port=1)._stock.host == "http://box:11434"
    monkeypatch.delenv("ALOS_OLLAMA_BASE_URL")
    monkeypatch.setenv("ALOS_SWARM_OLLAMA", "http://old:11434")
    with pytest.warns(FutureWarning, match="ALOS_OLLAMA_BASE_URL"):
        assert resolve_base_url() == "http://old:11434"
    monkeypatch.setenv("ALOS_OLLAMA_BASE_URL", "http://new:11434")
    with pytest.warns(FutureWarning):
        assert resolve_base_url() == "http://new:11434"


def test_dispatcher_still_imports_without_pydantic() -> None:
    """Spec 029 plan: the dispatcher runs where the full ALOS environment is not installed."""
    code = "import sys; sys.modules['pydantic'] = None; import alos.swarm.dispatcher"
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr


def test_doctor_still_reads_the_old_host_name_from_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from alos.runtime import run_doctor

    monkeypatch.delenv("ALOS_OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("ALOS_SWARM_OLLAMA", raising=False)
    (tmp_path / ".env").write_text("ALOS_SWARM_OLLAMA=http://dotenv-host:1\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    report = run_doctor(home=tmp_path / "home", mock=True)
    assert report["checks"]["ollama"]["host"] == "http://dotenv-host:1"
    monkeypatch.setenv("ALOS_OLLAMA_BASE_URL", "http://primary:1")
    report = run_doctor(home=tmp_path / "home", mock=True)
    assert report["checks"]["ollama"]["host"] == "http://primary:1"
