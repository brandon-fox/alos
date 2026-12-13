"""Property-based parser, schema, sandbox, and Python-vs-Rust differential fuzz suites.

Spec: specs/035-parallel-testing-and-qa-matrix/spec.md (FR-011)
ADR: ADR-0020
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from alos.core.config import ALOSConfig
from alos.domain.inference import JobResult
from alos.schemas.actions import (
    ActionPlan,
    EmailDraft,
    GoogleCalendarEvent,
    TodoistTaskCreate,
    VaultNoteUpdate,
    WebSearchQuery,
)
from alos.swarm import dispatcher, sandbox

pytestmark = [pytest.mark.fuzz, pytest.mark.source]

SAFE_TEXT = st.text(
    alphabet=st.characters(blacklist_categories=["Cs"], blacklist_characters="\x00"),
    min_size=0,
    max_size=120,
)


@given(
    title=SAFE_TEXT.filter(lambda s: len(s.strip()) > 0),
    priority=st.integers(min_value=1, max_value=4),
    labels=st.lists(SAFE_TEXT, max_size=4),
    query=SAFE_TEXT,
)
def test_fuzz_pydantic_action_schemas_and_config_roundtrip(
    title: str, priority: int, labels: list[str], query: str
) -> None:
    """FR-011: Action schemas & ALOSConfig survive arbitrary Unicode JSON round-trips."""
    todo = TodoistTaskCreate(title=title, priority=priority, labels=labels)
    cal = GoogleCalendarEvent(
        title=title,
        start_time="2026-11-23T10:00:00",
        end_time="2026-11-23T11:00:00",
    )
    mail = EmailDraft(to_email="user@example.com", subject=title, body=query)
    note = VaultNoteUpdate(filename="note.md", content=query)
    search = WebSearchQuery(query=query)
    plan = ActionPlan(plan_id="p-1", goal=title, actions=[todo, cal, mail, note, search])

    dumped = plan.model_dump_json()
    restored = ActionPlan.model_validate_json(dumped)
    assert restored.goal == title
    assert len(restored.actions) == 5

    cfg = ALOSConfig(vault_dir=title, mock_mode=True)
    assert cfg.to_dict()["vault_dir"] == title


@given(
    rel_attempt=st.sampled_from(
        [
            "../outside.py",
            "../../etc/passwd",
            "/abs/escape.py",
            "",
            "missing.py",
        ]
    ),
    code=st.sampled_from([None, 0, 1, 2, 5, 125, 126, 127]),
    passed_n=st.integers(min_value=0, max_value=50),
    failed_n=st.integers(min_value=0, max_value=50),
)
def test_fuzz_sandbox_path_traversal_mutate_and_classify(
    tmp_path: Path,
    rel_attempt: str,
    code: int | None,
    passed_n: int,
    failed_n: int,
) -> None:
    """FR-011: Sandbox rejects path traversal, comma mounts, and classifies pytest exit codes."""
    repo = tmp_path / "sb_repo"
    repo.mkdir(exist_ok=True)
    (repo / "ok.py").write_text("x = 1 + 2\n", encoding="utf-8")

    with pytest.raises(sandbox.SandboxError):
        sandbox.bind(Path("/bad,comma/path"), "/repo")

    changed, why = sandbox.mutant_source(
        repo, {"file": rel_attempt, "line": "x = 1 + 2", "mutated": "x = 1 - 2"}
    )
    assert changed is None and why == "not_found"

    # Syntax-invalid mutation must return ("None", "invalid")
    bad_syn, syn_why = sandbox.mutant_source(
        repo, {"file": "ok.py", "line": "x = 1 + 2", "mutated": "def broken(:"}
    )
    assert bad_syn is None and syn_why == "invalid"

    out_str = f"=== {passed_n} passed, {failed_n} failed in 0.12s ==="
    if code in sandbox.RUNTIME_FAILED:
        with pytest.raises(sandbox.SandboxError):
            sandbox.classify(code, out_str)
    else:
        res = sandbox.classify(code, out_str)
        assert res["state"] in {"timeout", "passed", "failed", "empty", "error"}


@given(
    payload=st.dictionaries(
        keys=st.sampled_from(["summary", "score", "items", "extra"]),
        values=st.one_of(st.text(max_size=20), st.integers(), st.booleans(), st.none()),
        max_size=4,
    )
)
def test_fuzz_dispatcher_schema_errors_and_judge(payload: dict[str, object]) -> None:
    """FR-011: dispatcher.schema_errors and judge validate arbitrary JSON objects safely."""
    schema = {
        "type": "object",
        "required": ["summary", "score"],
        "properties": {
            "summary": {"type": "string", "minLength": 1},
            "score": {"type": "integer"},
        },
        "additionalProperties": False,
    }
    errs = list(dispatcher.schema_errors(payload, schema))
    reply = JobResult(json.dumps(payload), "fuzz", "stop")
    parsed, reason = dispatcher.judge(reply, schema)
    if not errs:
        assert reason is None and parsed == payload
    else:
        assert reason is not None
