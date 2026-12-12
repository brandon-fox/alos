"""One composition root wires every entry point.

Spec: specs/040-local-model-brain/spec.md (FR-4009, FR-4010)
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest

from alos import cli
from alos.config import bootstrap
from alos.core.context_assembler import ContextPayload as LegacyContext
from alos.core.planner import PlannerNode
from alos.domain.models.chat import ChatReply
from alos.domain.models.context import ContextPayload

_TASK = {"action_type": "todoist_create_task", "title": "Renew passport", "priority": 2}

# Legacy sites that still build their own use case; each is outside the dual loop.
_ALLOWED = {
    "alos/config/bootstrap.py",
    "alos/core/context_assembler.py",
    "alos/engine/langgraph_n8n_loop.py",
    "alos/integrations/speckit/archiver.py",
    "alos/integrations/speckit/lifecycle.py",
}


class FakeChat:
    """ChatModelPort fake that answers one valid Todoist task and records calls."""

    def __init__(self) -> None:
        self.calls: list[list[dict[str, str]]] = []

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        schema: dict[str, Any] | None = None,
    ) -> ChatReply:
        self.calls.append(messages)
        return ChatReply(content=json.dumps(_TASK), model=model or "fake")


@pytest.fixture
def fake_chat(monkeypatch: pytest.MonkeyPatch) -> FakeChat:
    fake = FakeChat()
    monkeypatch.setattr(bootstrap, "OllamaLLMAdapter", lambda *_a, **_k: fake)
    return fake


def _ask(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mock: bool, query: str) -> Any:
    monkeypatch.setenv("ALOS_MOCK_MODE", "true" if mock else "false")
    monkeypatch.setenv("ALOS_TELEMETRY_ENABLED", "false")
    monkeypatch.setenv("ALOS_AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("ALOS_DECISION_LOG_PATH", str(tmp_path / "decision.jsonl"))
    cli.main(["ask", query, "--vault", str(tmp_path)])


def test_alos_ask_uses_the_local_model_planner(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fake_chat: FakeChat,
) -> None:
    _ask(monkeypatch, tmp_path, mock=False, query="remind me to renew the passport")
    out = json.loads(capsys.readouterr().out)
    assert len(fake_chat.calls) == 1
    assert out["final_action"]["title"] == "Renew passport"


def test_mock_mode_keeps_the_keyword_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fake_chat: FakeChat,
) -> None:
    _ask(monkeypatch, tmp_path, mock=True, query="add a todoist task")
    out = json.loads(capsys.readouterr().out)
    assert fake_chat.calls == []
    assert out["final_action"]["title"] == "Schedule quarterly review"


def test_planner_node_uses_the_injected_use_case_with_its_context() -> None:
    seen: list[Any] = []

    class Spy:
        def execute(self, *args: Any, **kwargs: Any) -> str:
            seen.append(args)
            return "drafted"

    ctx = LegacyContext(preferences=["No meetings after 5:00 PM"])
    node = PlannerNode(ctx, planner=Spy())  # type: ignore[arg-type]  # duck-typed spy
    assert node.generate_draft_action("anything", "too late") == "drafted"
    query, sent, critique = seen[0]
    assert (query, critique) == ("anything", "too late")
    assert isinstance(sent, ContextPayload) and sent.preferences == ctx.preferences


def _use_case_calls(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and (name := getattr(n.func, "attr", getattr(n.func, "id", "")))
        and name.endswith("UseCase")
    ]


def test_no_use_case_is_built_outside_the_composition_root() -> None:
    root = Path(__file__).resolve().parents[1]
    hits = [
        f"{rel}:{line}"
        for p in sorted((root / "alos").rglob("*.py"))
        if (rel := p.relative_to(root).as_posix()) not in _ALLOWED
        for line in _use_case_calls(p)
    ]
    assert hits == [], "Build use cases in alos/config/bootstrap.py only:\n" + "\n".join(hits)
