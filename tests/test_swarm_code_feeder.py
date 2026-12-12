"""Unit tests for the spec 029 stage 3 code feeder that refill the spec 032/037 queue daemon."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import select

from alos.db.models import ComputeQueueJobModel
from alos.db.session import DatabaseManager
from alos.runtime import RuntimePaths
from alos.swarm.code_feeder import FEED_WORKFLOWS, code_items, run_feeders
from alos.swarm.queue import _build_default_stack, _run_daemon, main, mock_prompt_executor


def _repo(root: Path) -> Path:
    (root / "specs" / "001-demo").mkdir(parents=True)
    (root / "specs" / "001-demo" / "spec.md").write_text("# Demo\nStatus: Draft\n", "utf-8")
    (root / "specs" / "001-demo" / "tasks.md").write_text("- [ ] Task 1\n", "utf-8")
    (root / "pkg").mkdir()
    (root / "pkg" / "mod.py").write_text("def f():\n    return 1\n", "utf-8")
    (root / "README.md").write_text("readme\n", "utf-8")
    (root / ".venv" / "lib").mkdir(parents=True)
    (root / ".venv" / "lib" / "dep.py").write_text("x = 1\n", "utf-8")
    return root


def test_code_feeder_queues_spec_audits_and_reviews_only(tmp_path: Path) -> None:
    """Feeders generate no drafts: code feeder emits spec_audit and code_review jobs only."""
    items = code_items(_repo(tmp_path / "repo"), "brandon-fox/alos")
    by_ref = {i.source_ref: i for i in items}
    assert set(by_ref) == {"specs/001-demo/spec.md", "pkg/mod.py"}
    assert by_ref["specs/001-demo/spec.md"].workflow_type == "spec_audit"
    assert by_ref["specs/001-demo/spec.md"].model_tier == "fast_coder"
    assert by_ref["pkg/mod.py"].workflow_type == "code_review"
    assert by_ref["pkg/mod.py"].model_tier == "architect"
    assert {i.workflow_type for i in items} <= FEED_WORKFLOWS
    assert not FEED_WORKFLOWS & {"test_draft", "task_patch"}


def test_only_changed_inputs_are_queued(tmp_path: Path) -> None:
    """An input whose content hash is unchanged is not queued again; an edit re-queues it."""
    repo = _repo(tmp_path / "repo")
    paths = RuntimePaths.resolve(tmp_path / "home")
    db_url = paths.resolve_db_url()
    feed = {"brandon-fox/alos": repo}

    first = run_feeders(db_url, paths, repos=feed, max_jobs=50)
    assert first["queued"] == 2 and first["skipped_unchanged"] == 0

    second = run_feeders(db_url, paths, repos=feed, max_jobs=50)
    assert second["queued"] == 0 and second["skipped_unchanged"] == 2

    (repo / "pkg" / "mod.py").write_text("def f():\n    return 2\n", "utf-8")
    third = run_feeders(db_url, paths, repos=feed, max_jobs=50)
    assert third["queued"] == 1
    assert third["job_ids"][0].startswith("feed-code-")


def test_cap_takes_newest_inputs_and_leaves_rest_for_next_feed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    for n in range(5):
        note = repo / f"m{n}.py"
        note.write_text(f"x = {n}\n", "utf-8")
        os.utime(note, (1_000 + n, 1_000 + n))
    paths = RuntimePaths.resolve(tmp_path / "home")
    db_url = paths.resolve_db_url()

    first = run_feeders(db_url, paths, repos={"r": repo}, max_jobs=2)
    assert first["queued"] == 2 and first["deferred"] == 3
    with DatabaseManager(db_url=db_url).get_session() as session:
        refs = sorted(
            r.payload["source_ref"] for r in session.scalars(select(ComputeQueueJobModel))
        )
    assert refs == ["m3.py", "m4.py"]

    second = run_feeders(db_url, paths, repos={"r": repo}, max_jobs=10)
    assert second["queued"] == 3


def test_payload_is_a_burn_artifact_with_truncated_input(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "big.py").write_text("x" * 50_000, "utf-8")
    item = code_items(repo, "brandon-fox/alos", max_chars=1_000)[0]
    assert item.payload["write_artifact"] is True
    assert item.payload["source_ref"] == "pkg/big.py"
    assert "[truncated" in item.payload["prompt"]
    assert len(item.payload["prompt"]) < 1_200
    assert len(item.job_id) <= 120


def test_feed_cli_enqueues_into_daemon_queue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path / "repo")
    home = tmp_path / "home"
    rc = main(
        [
            "--home",
            str(home),
            "--mock",
            "feed",
            "--repo",
            f"brandon-fox/alos={repo}",
            "--max-jobs",
            "10",
        ]
    )
    assert rc == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["queued"] == 2


def test_daemon_feeds_when_queue_is_empty(tmp_path: Path) -> None:
    """The standing loop refills itself from the feeders instead of logging starved."""
    paths = RuntimePaths.resolve(tmp_path / "home")
    db_url = paths.resolve_db_url()
    repo = _repo(tmp_path / "repo")
    loop = _build_default_stack(db_url, mock_mode=True)
    calls: list[int] = []

    def feed() -> dict[str, object]:
        result = run_feeders(db_url, paths, repos={"r": repo}, max_jobs=10)
        calls.append(int(result["queued"]))
        return result

    stopper = threading.Event()
    threading.Timer(0.3, stopper.set).start()
    rc = _run_daemon(
        loop,
        executor=mock_prompt_executor,
        paths=paths,
        poll_s=0.01,
        ledger_interval_s=60.0,
        max_ticks=None,
        stop_event=stopper,
        feed_fn=feed,
        feed_every_s=3600.0,
    )
    assert rc == 0
    assert calls == [2]  # fed once at start; interval keeps it from re-walking every tick


def test_same_file_in_two_repos_gets_two_jobs(tmp_path: Path) -> None:
    a = _repo(tmp_path / "a")
    b = _repo(tmp_path / "b")
    ids_a = {i.job_id for i in code_items(a, "owner/a")}
    ids_b = {i.job_id for i in code_items(b, "owner/b")}
    assert ids_a.isdisjoint(ids_b)


def test_symlinks_are_never_read(tmp_path: Path) -> None:
    outside = tmp_path / "secret.py"
    outside.write_text("TOKEN = 'x'\n", "utf-8")
    repo = _repo(tmp_path / "repo")
    try:
        (repo / "pkg" / "link.py").symlink_to(outside)
    except OSError as exc:  # Windows without Developer Mode or admin cannot create symlinks
        pytest.skip(f"symlinks unavailable here: {exc}")
    refs = {i.source_ref for i in code_items(repo, "owner/r")}
    assert "pkg/link.py" not in refs
    assert "pkg/mod.py" in refs


def test_unreadable_file_is_skipped_not_fatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path / "repo")
    real_read = Path.read_bytes

    def flaky(self: Path) -> bytes:
        if self.name == "mod.py":
            raise PermissionError("locked")
        return real_read(self)

    monkeypatch.setattr(Path, "read_bytes", flaky)
    refs = {i.source_ref for i in code_items(repo, "owner/r")}
    assert refs == {"specs/001-demo/spec.md"}


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_git_checkout_queues_only_tracked_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "tracked.py").write_text("a = 1\n", "utf-8")
    (repo / "pkg" / "untracked.py").write_text("b = 1\n", "utf-8")
    (repo / "pkg" / "ignored.py").write_text("c = 1\n", "utf-8")
    (repo / ".gitignore").write_text("pkg/ignored.py\n", "utf-8")
    git = shutil.which("git") or "git"
    subprocess.run([git, "init", "-q", str(repo)], check=True)  # noqa: S603
    subprocess.run([git, "-C", str(repo), "add", "pkg/tracked.py", ".gitignore"], check=True)  # noqa: S603
    refs = {i.source_ref for i in code_items(repo, "owner/r")}
    assert refs == {"pkg/tracked.py"}


def test_overlapping_feed_skips_ids_another_feed_queued(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second feed that read the queue before the first inserted must not abort."""
    repo = _repo(tmp_path / "repo")
    paths = RuntimePaths.resolve(tmp_path / "home")
    db_url = paths.resolve_db_url()
    run_feeders(db_url, paths, repos={"r": repo}, max_jobs=50)

    real_scalars = __import__("sqlalchemy.orm", fromlist=["Session"]).Session.scalars

    def stale_scalars(self: object, *args: object, **kwargs: object) -> Iterator[str]:
        return iter(())  # pretend nothing was queued when this feed read the queue

    monkeypatch.setattr("sqlalchemy.orm.Session.scalars", stale_scalars)
    second = run_feeders(db_url, paths, repos={"r": repo}, max_jobs=50)
    monkeypatch.setattr("sqlalchemy.orm.Session.scalars", real_scalars)
    assert second["queued"] == 0
    assert second["skipped_unchanged"] == 2


def test_missing_checkout_is_reported_not_silent(tmp_path: Path) -> None:
    paths = RuntimePaths.resolve(tmp_path / "home")
    result = run_feeders(
        paths.resolve_db_url(), paths, repos={"gone/repo": tmp_path / "nope"}, max_jobs=5
    )
    assert result["missing_repos"] == ["gone/repo"]
    rc = main(
        ["--home", str(tmp_path / "home"), "--mock", "feed", "--repo", f"x/y={tmp_path / 'nope'}"]
    )
    assert rc == 2
