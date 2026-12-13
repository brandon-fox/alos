"""One composition root wires every entry point.

Spec: specs/040-local-model-brain/spec.md (FR-4009, FR-4010)
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from alos.core.context_assembler import ContextPayload as LegacyContext
from alos.core.planner import PlannerNode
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
