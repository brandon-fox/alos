"""Spec 039 risk classifier (FR-3908, User Story 3) over fixture diffs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from alos.swarm.build import risk


def diff_for(*paths: str) -> str:
    return "".join(
        f"diff --git a/{p} b/{p}\n--- a/{p}\n+++ b/{p}\n@@ -1 +1 @@\n-a\n+b\n" for p in paths
    )


LOW = (  # noqa: SIM905  # a split string keeps the fixture compact
    "alos/swarm/queue.py tests/test_queue.py docs/swarm.md specs/039-x/tasks.md"
).split()
HIGH = (  # noqa: SIM905  # a split string keeps the fixture compact
    ".github/workflows/quality-gate.yml docs/adr/0028-x.md pyproject.toml "
    "uv.lock Dockerfile.sandbox crates/ade/src/lib.rs README.md"
).split()
PROTECTED = (  # noqa: SIM905  # a split string keeps the fixture compact
    ".specify/memory/constitution.md .github/rulesets/main-branch.json .github/CODEOWNERS "
    "alos/templates/build/risk.json alos/swarm/build/risk.py alos/swarm/build/publish.py"
).split()


@pytest.mark.parametrize("paths", [(p,) for p in LOW] + [tuple(LOW[:2])])
def test_low_paths(paths: tuple[str, ...]) -> None:
    result = risk.classify(diff_for(*paths))
    assert result.tier == "LOW"
    assert result.labels == ("alos-loop",)
    assert result.auto_merge_eligible


@pytest.mark.parametrize("path", HIGH)
def test_high_paths_and_unknown_paths_fail_closed(path: str) -> None:
    result = risk.classify(diff_for("alos/swarm/queue.py", path))
    assert result.tier == "HIGH"
    assert "do-not-merge" in result.labels
    assert not result.auto_merge_eligible
    assert path in result.by_tier["HIGH"]


@pytest.mark.parametrize("path", PROTECTED)
def test_protected_paths_win_over_everything(path: str) -> None:
    result = risk.classify(diff_for(".github/workflows/x.yml", path))
    assert result.tier == "PROTECTED"
    assert result.labels == ("alos-loop", "do-not-merge")
    assert result.escalate


def test_new_and_deleted_files_and_renames_count_both_sides() -> None:
    added = "--- /dev/null\n+++ b/alos/new.py\n@@ -0,0 +1 @@\n+x\n"
    deleted = "--- a/.github/CODEOWNERS\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
    renamed = "diff --git a/alos/a.py b/uv.lock\nsimilarity index 100%\nrename from alos/a.py\n"
    assert risk.touched_paths(added) == ["alos/new.py"]
    assert risk.classify(added).tier == "LOW"
    assert risk.classify(deleted).tier == "PROTECTED"
    assert risk.touched_paths(renamed) == ["alos/a.py", "uv.lock"]
    assert risk.classify(renamed).tier == "HIGH"


def test_empty_diff_is_high_not_low() -> None:
    result = risk.classify("")
    assert result.tier == "HIGH"
    assert result.paths == ()


def test_auto_merge_off_keeps_low_on_hold() -> None:
    result = risk.classify(diff_for("alos/x.py"), auto_merge=False)
    assert result.tier == "LOW"
    assert result.labels == ("alos-loop", "do-not-merge")
    assert not result.auto_merge_eligible


def test_config_path_is_read_and_validated(tmp_path: Path) -> None:
    cfg = tmp_path / "risk.json"
    cfg.write_text(json.dumps({"protected": ["x/"], "high": [], "low": ["y/"]}), encoding="utf-8")
    loaded = risk.load_config(cfg)
    assert risk.classify(diff_for("x/a.py"), loaded).tier == "PROTECTED"
    assert risk.classify(diff_for("y/a.py"), loaded).tier == "LOW"
    cfg.write_text(json.dumps({"protected": "x/"}), encoding="utf-8")
    with pytest.raises(ValueError, match="protected"):
        risk.load_config(cfg)


def test_shipped_config_marks_itself_and_the_build_modules_protected() -> None:
    cfg = risk.load_config()
    assert risk.tier_of("alos/templates/build/risk.json", cfg) == "PROTECTED"
    for module in Path(risk.__file__).parent.glob("*.py"):
        assert risk.tier_of(f"alos/swarm/build/{module.name}", cfg) == "PROTECTED"


def test_names_with_spaces_and_git_quoting_are_read_whole() -> None:
    spaced = "--- a/docs/release notes.md\t2026-01-01\n+++ b/docs/release notes.md\n"
    quoted = '--- "a/docs/caf\\303\\251 \\"x\\".md"\n+++ "b/docs/caf\\303\\251 \\"x\\".md"\n'
    renamed = "diff --git a/a b/b\nrename from alos/old name.py\nrename to uv.lock\n"
    assert risk.touched_paths(spaced) == ["docs/release notes.md"]
    assert risk.touched_paths(quoted) == ['docs/caf\u00e9 "x".md']
    assert risk.touched_paths(renamed) == ["a", "b", "alos/old name.py", "uv.lock"]


def test_header_like_lines_inside_a_hunk_are_content() -> None:
    body = "--- a/docs/x.md\n+++ b/docs/x.md\n@@ -1,2 +1 @@\n--- .github/CODEOWNERS\n keep\n"
    got = risk.touched_paths(body + "--- a/alos/y.py\n+++ b/alos/y.py\n@@ -1 +1 @@\n-a\n+b\n")
    assert got == ["docs/x.md", "alos/y.py"]
