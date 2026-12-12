"""Read-only queue replay report: queue ``succeeded`` next to per-job verdicts (spec 041 FR-4116).

Run on the workstation:
    uv run python -m alos.evals.replay --since 2026-12-12T07:07:56Z [--repo PATH]

``--since`` defaults to the running daemon's start in ``<ALOS_HOME>/run/governor.lock``.
Citations are read at the payload's ``head``; without one, at the last ``main`` commit before
the job was created, and the report marks that commit as inferred (FR-4114).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess  # nosec B404 - fixed git argv, no shell
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from alos.evals.scoring import JobRecord, Verdict, score_job

GitRunner = Callable[[list[str]], str]
RATE_DENOMINATOR_EXCLUDES = {"pending"}


def _utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00").replace(" ", "T"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _db_ts(ts: str) -> str:
    """Queue timestamps are naive UTC ``YYYY-MM-DD HH:MM:SS``."""
    return _utc(ts).strftime("%Y-%m-%d %H:%M:%S")


def load_jobs(db_path: str, since: str) -> list[JobRecord]:
    """Jobs updated at or after ``since``, read through a read-only SQLite URI."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "select job_id, workflow_type, state, payload, result_json, last_error, created_at "
            "from compute_work_queue where updated_at >= ? order by updated_at",
            (_db_ts(since),),
        ).fetchall()
    finally:
        con.close()
    jobs = []
    for job_id, workflow, state, payload, result, last_error, created_at in rows:
        loaded = json.loads(payload) if payload else {}
        loaded = dict(loaded) if isinstance(loaded, dict) else {}
        loaded.setdefault("_created_at", created_at)
        res = json.loads(result) if result else {}
        jobs.append(
            JobRecord(
                job_id, workflow, state, loaded, res if isinstance(res, dict) else {}, last_error
            )
        )
    return jobs


def infer_head(
    payload: Mapping[str, Any], created_at: str, git: GitRunner, ref: str = "main"
) -> tuple[str, bool]:
    """(commit, inferred): the payload's ``head``, else the last ``ref`` commit before creation."""
    if payload.get("head"):
        return str(payload["head"]), False
    before = _utc(created_at).replace(microsecond=0).isoformat()
    return git(["rev-list", "-1", f"--before={before}", ref]).strip(), True


def git_runner(repo: Path) -> GitRunner:
    """Return a runner for read-only git commands in ``repo``; failures read as empty output."""
    git_bin = shutil.which("git")
    if git_bin is None:
        raise RuntimeError("git is not installed")

    def run(args: list[str]) -> str:
        # Fixed argument vector with the resolved git binary; no shell.
        proc = subprocess.run(  # noqa: S603  # nosec B603
            [git_bin, "-C", str(repo), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
        return proc.stdout if proc.returncode == 0 else ""

    return run


def reader_at(git: GitRunner, commit: str) -> Callable[[str], str | None]:
    """Read a file as it was at ``commit``; ``None`` when it did not exist."""
    cache: dict[str, str | None] = {}

    def read(path: str) -> str | None:
        if path not in cache:
            cache[path] = git(["show", f"{commit}:{path}"]) or None
        return cache[path]

    return read


def render_report(
    jobs: Sequence[JobRecord], verdicts: Sequence[Verdict], heads: Sequence[str] = ()
) -> str:
    """FR-4116 table: queue succeeded, verified, failed (first failed check), unverified, rate."""
    by_type: dict[str, list[tuple[JobRecord, Verdict]]] = defaultdict(list)
    for job, verdict in zip(jobs, verdicts, strict=True):
        by_type[job.workflow_type].append((job, verdict))
    lines = [
        "| type | queue succeeded | verified | failed | unverified | verified rate "
        "| top failed check |",
        "|---|---|---|---|---|---|---|",
    ]
    pairs = list(zip(jobs, verdicts, strict=True))
    for name, sel in [*sorted(by_type.items()), ("ALL", pairs)]:
        counts = Counter(v.verdict for _, v in sel)
        scored = sum(n for k, n in counts.items() if k not in RATE_DENOMINATOR_EXCLUDES)
        rate = f"{counts['verified'] / scored:.0%}" if scored else "n/a"
        top = Counter(v.check for _, v in sel if v.verdict == "failed").most_common(1)
        top_check = f" {top[0][0]} |" if top and name != "ALL" else ""
        succeeded = sum(j.state == "succeeded" for j, _ in sel)
        lines.append(
            f"| {name} | {succeeded} | {counts['verified']} | {counts['failed']} "
            f"| {counts['unverified']} "
            f"| {rate} |{top_check}"
        )
    lines.append("")
    lines += [
        f"- `{j.job_id}` {j.workflow_type}: {v.verdict}, {v.check} {v.detail}".rstrip()
        for j, v in pairs
    ]
    if heads:
        lines.append("\nCitations checked at: " + ", ".join(sorted(set(heads))))
    return "\n".join(lines) + "\n"


def _default_since(home: Path) -> str:
    lock = home / "run" / "governor.lock"
    if lock.is_file():
        return str(json.loads(lock.read_text(encoding="utf-8"))["started_at"])
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0).isoformat()


def main(argv: Sequence[str] | None = None) -> int:
    """Score every job in the window and print the report."""
    parser = argparse.ArgumentParser(
        prog="python -m alos.evals.replay", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--home", default=os.environ.get("ALOS_HOME", str(Path.home() / ".alos")))
    parser.add_argument("--since", help="UTC ISO time; default: daemon start")
    parser.add_argument("--repo", default=".", help="git checkout used to read sources at head")
    args = parser.parse_args(argv)
    home = Path(args.home)
    jobs = load_jobs(
        (home / "queue" / "compute_queue.db").as_posix(), args.since or _default_since(home)
    )
    git = git_runner(Path(args.repo))
    verdicts, heads = [], []
    for job in jobs:
        commit, inferred = infer_head(job.payload, str(job.payload.get("_created_at", "")), git)
        heads.append(f"{commit[:7]}{' (inferred)' if inferred else ''}")
        verdicts.append(score_job(job, reader_at(git, commit)))
    print(render_report(jobs, verdicts, heads))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
