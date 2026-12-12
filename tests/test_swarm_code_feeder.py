"""Unit tests for the spec 029 stage 3 code feeder that refill the spec 032/037 queue daemon."""

from __future__ import annotations

import itertools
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

# Ten non-blank lines: past the trivial-file floor, so the feeder reviews it.
BODY = "def f(x):\n" + "".join(f"    x += {n}\n" for n in range(8)) + "    return x\n"


def _git(repo: Path, *args: str) -> str:
    """Run git in a test repo and return stdout."""
    git = shutil.which("git") or "git"
    # Fixed argv built from test literals and a temp path; no shell, no user input.
    return subprocess.run(  # noqa: S603
        [git, "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _repo(root: Path) -> Path:
    (root / "specs" / "001-demo").mkdir(parents=True)
    (root / "specs" / "001-demo" / "spec.md").write_text("# Demo\nStatus: Draft\n", "utf-8")
    (root / "specs" / "001-demo" / "tasks.md").write_text("- [ ] Task 1\n", "utf-8")
    (root / "pkg").mkdir()
    (root / "pkg" / "mod.py").write_text(BODY, "utf-8")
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

    (repo / "pkg" / "mod.py").write_text(BODY + "# edited\n", "utf-8")
    third = run_feeders(db_url, paths, repos=feed, max_jobs=50)
    assert third["queued"] == 1
    assert third["job_ids"][0].startswith("feed-code-")


def test_cap_takes_newest_inputs_and_leaves_rest_for_next_feed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    for n in range(5):
        note = repo / f"m{n}.py"
        note.write_text(BODY + f"y = {n}\n", "utf-8")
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


def test_payload_is_a_burn_artifact_with_numbered_lines(tmp_path: Path) -> None:
    """Spec 041 FR-4114: the worker sees line numbers, so a path:line citation can be checked."""
    item = code_items(_repo(tmp_path / "repo"), "brandon-fox/alos")
    review = next(i for i in item if i.source_ref == "pkg/mod.py")
    prompt = review.payload["prompt"]
    assert review.payload["write_artifact"] is True
    assert "    1| def f(x):\n" in prompt
    assert "   10|     return x\n" in prompt
    assert "pkg/mod.py:<line>" in prompt
    assert review.payload["lines"] == [1, 10]


def test_long_file_is_chunked_with_absolute_line_numbers(tmp_path: Path) -> None:
    """A file past the budget becomes several jobs that cover every line, never a cut-off tail."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "big.py").write_text(
        "".join(f"value_{n} = {n}\n" for n in range(1, 301)), "utf-8"
    )
    items = code_items(repo, "brandon-fox/alos", max_chars=2_000)
    assert len(items) > 1
    assert len({i.job_id for i in items}) == len(items)
    assert all(len(i.job_id) <= 120 for i in items)
    ranges = [i.payload["lines"] for i in items]
    assert ranges[0][0] == 1 and ranges[-1][1] == 300
    assert all(a[1] + 1 == b[0] for a, b in itertools.pairwise(ranges))
    second = items[1]
    first_line = ranges[1][0]
    assert f"{first_line:>5}| value_{first_line} = {first_line}\n" in second.payload["prompt"]
    assert all("[truncated" not in i.payload["prompt"] for i in items)


def test_one_overlong_line_is_cut_not_dropped(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "wide.py").write_text(BODY + "x = '" + "y" * 5_000 + "'\n", "utf-8")
    items = code_items(repo, "brandon-fox/alos", max_chars=1_000)
    assert items[-1].payload["lines"][1] == 11
    assert "[line truncated]" in items[-1].payload["prompt"]
    assert all(len(i.payload["prompt"]) < 1_600 for i in items)


def test_trivial_files_are_not_reviewed(tmp_path: Path) -> None:
    """A 3-5 line __init__.py gives the reviewer nothing to cite; spec audits are unaffected."""
    repo = _repo(tmp_path / "repo")
    (repo / "pkg" / "__init__.py").write_text('"""Pkg."""\n\nfrom pkg.mod import f\n', "utf-8")
    refs = {i.source_ref for i in code_items(repo, "owner/r")}
    assert "pkg/__init__.py" not in refs
    assert refs == {"specs/001-demo/spec.md", "pkg/mod.py"}


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_payload_records_head_commit(tmp_path: Path) -> None:
    """Spec 041 FR-4114: new producers record head, so citations are checked at the right commit."""
    repo = _repo(tmp_path / "repo")
    _git(repo.parent, "init", "-q", str(repo))
    _git(repo, "add", "-A")
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "init",
    )
    head = _git(repo, "rev-parse", "HEAD")
    items = code_items(repo, "owner/r")
    assert items and all(i.payload["head"] == head for i in items)


def test_payload_has_no_head_outside_git(tmp_path: Path) -> None:
    items = code_items(_repo(tmp_path / "repo"), "owner/r")
    assert items and all("head" not in i.payload for i in items)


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
    (repo / "pkg" / "tracked.py").write_text(BODY + "a = 1\n", "utf-8")
    (repo / "pkg" / "untracked.py").write_text(BODY + "b = 1\n", "utf-8")
    (repo / "pkg" / "ignored.py").write_text(BODY + "c = 1\n", "utf-8")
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


def test_line_numbers_count_only_newlines(tmp_path: Path) -> None:
    """U+2028 or a form feed inside a literal must not add a row and shift later citations."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "sep.py").write_text('S = "a\u2028b\x0cc"\r\n' + BODY, "utf-8")
    review = code_items(repo, "owner/r")[0]
    assert review.payload["lines"] == [1, 11]
    assert "   11|     return x\n" in review.payload["prompt"]


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_files_edited_since_head_are_not_fed(tmp_path: Path) -> None:
    """The prompt must match the recorded head, or FR-4114 checks code that isn't there."""
    repo = _repo(tmp_path / "repo")
    _git(repo.parent, "init", "-q", str(repo))
    _git(repo, "add", "-A")
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    _git(repo, *ident, "-c", "commit.gpgsign=false", "commit", "-qm", "init")
    (repo / "pkg" / "mod.py").write_text(BODY + "# local edit\n", "utf-8")
    refs = {i.source_ref for i in code_items(repo, "owner/r")}
    assert refs == {"specs/001-demo/spec.md"}
