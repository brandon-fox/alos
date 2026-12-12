"""Code feeder (spec 029 stage 3, group 4): keeps the queue daemon from starving.

A feeder is a script, not a model. It walks its inputs and queues one job for each input whose
content changed since that input was last queued. The job id carries the content hash, so an
unchanged input maps to an id the queue already holds and is skipped; an edited input maps to
a new id. Output goes through the burn executor, which writes each deliverable under
``vault/Bus/Results`` marked as unreviewed local-model output.

Only group 4 (code) lives here. Group 1 (brain) is built separately; the other groups need the
bus request flow and a collector and are not built. The daemon takes any feed function, so
other groups plug into the same ``--feed-every-s`` hook.

Spec: specs/029-local-swarm-dispatcher/spec.md (Stage 3: feeders and the vault bus, Task 21)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess  # nosec B404
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from alos.db.models import ComputeQueueJobModel
from alos.db.session import DatabaseManager
from alos.runtime import RuntimePaths, bootstrap_home

# Spec 029 classes mapped onto spec 032 tiers: extract -> fast_coder (qwen2.5-coder 7B),
# hard -> architect (qwen3-coder 30B).
FEED_WORKFLOWS = frozenset({"spec_audit", "code_review"})
FEED_PRIORITY = 30  # below the default 50, so staged backlog work runs first
DEFAULT_MAX_CHARS = 12_000
DEFAULT_MAX_JOBS = 100
# A code file with fewer non-blank lines (a 3-5 line __init__.py) gives a reviewer nothing to cite.
MIN_REVIEW_LINES = 8
# Bump when the prompt format changes, so every input is queued once under the new format.
FEED_FORMAT = "numbered-v1"

CODE_SUFFIXES = frozenset({".py", ".rs"})
SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "target", "__pycache__"})


@dataclass(frozen=True)
class FeedItem:
    """One job a feeder wants queued."""

    job_id: str
    repo_slug: str
    workflow_type: str
    model_tier: str
    source_ref: str
    mtime: float
    payload: dict[str, Any]


def _digest(data: bytes, size: int) -> str:
    return hashlib.sha256(data).hexdigest()[:size]


def _walk(root: Path, suffixes: Iterable[str]) -> list[Path]:
    wanted = set(suffixes)
    found: list[Path] = []
    for path in root.rglob("*"):
        rel_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts[:-1]):
            continue
        if path.is_file() and path.suffix in wanted:
            found.append(path)
    return found


def _git_files(root: Path) -> list[Path] | None:
    """Tracked files when ``root`` is a git work tree, so ignored and generated files stay out."""
    git_bin = shutil.which("git")
    if git_bin is None:
        return None
    try:
        # Fixed argument list with a resolved git binary, no shell.
        out = subprocess.run(  # noqa: S603  # nosec B603
            [git_bin, "-C", str(root), "ls-files", "-z"],
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return [root / rel for rel in out.decode("utf-8").split("\0") if rel]


def _git_head(root: Path) -> str | None:
    """Commit the checkout is at, so spec 041 FR-4114 checks citations against the right tree."""
    git_bin = shutil.which("git")
    if git_bin is None:
        return None
    try:
        # Fixed argument list with a resolved git binary, no shell.
        out = subprocess.run(  # noqa: S603  # nosec B603
            [git_bin, "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return out.decode("ascii", errors="replace").strip() or None


def _git_dirty(root: Path) -> set[str]:
    """Tracked paths whose working copy differs from HEAD; their bytes don't match ``head``."""
    git_bin = shutil.which("git")
    if git_bin is None:
        return set()
    try:
        # Fixed argument list with a resolved git binary, no shell.
        out = subprocess.run(  # noqa: S603  # nosec B603
            [git_bin, "-C", str(root), "diff", "--name-only", "-z", "HEAD"],
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {rel for rel in out.decode("utf-8").split("\0") if rel}


def _source_lines(text: str) -> list[str]:
    """Lines as git and editors number them: split on newlines only, not U+2028 or form feeds."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def _numbered_chunks(text: str, max_chars: int) -> list[tuple[int, int, str]]:
    """Split into ``(first, last, body)`` chunks of ``NNNNN| line`` rows, each near ``max_chars``.

    Line numbers stay absolute across chunks, so a citation from any chunk points into the file.
    A single line longer than the budget is cut, never dropped, so the numbering has no gaps.
    """
    chunks: list[tuple[int, int, str]] = []
    rows: list[str] = []
    size = 0
    first = 1
    for number, line in enumerate(_source_lines(text), start=1):
        row = f"{number:>5}| {line}\n"
        if len(row) > max_chars:
            row = row[:max_chars] + " [line truncated]\n"
        if rows and size + len(row) > max_chars:
            chunks.append((first, number - 1, "".join(rows)))
            rows, size, first = [], 0, number
        rows.append(row)
        size += len(row)
    if rows:
        chunks.append((first, first + len(rows) - 1, "".join(rows)))
    return chunks


def _citation_directive(rel: str, first: int, last: int, total: int) -> str:
    scope = f"lines {first}-{last} of {total}" if (first, last) != (1, total) else "the whole file"
    return (
        f"File {rel}, {scope}. Each row starts with its line number and a bar.\n"
        f"Cite every finding as {rel}:<line> using those numbers, and quote the code on that"
        " line. If you find nothing, cite the lines you checked.\n\n"
    )


def _make_items(
    root: Path,
    path: Path,
    group: str,
    repo_slug: str,
    workflow_type: str,
    model_tier: str,
    max_chars: int,
    head: str | None,
) -> list[FeedItem]:
    # Never follow a link: a tracked symlink could point at any file on the host.
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        return []
    try:
        raw = path.read_bytes()
        mtime = path.stat().st_mtime
    except OSError:
        return []  # one unreadable file must not stop the whole feed
    text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        return []
    non_blank = sum(1 for line in _source_lines(text) if line.strip())
    if workflow_type == "code_review" and non_blank < MIN_REVIEW_LINES:
        return []
    rel = path.relative_to(root).as_posix()
    chunks = _numbered_chunks(text, max_chars)
    total = chunks[-1][1]
    base_id = (
        f"feed-{group}-{_digest(f'{repo_slug}:{rel}'.encode(), 10)}"
        f"-{_digest(raw + FEED_FORMAT.encode(), 12)}"
    )
    items: list[FeedItem] = []
    for index, (first, last, body) in enumerate(chunks):
        whole = len(chunks) == 1
        payload: dict[str, Any] = {
            "title": f"{workflow_type}: {rel}" + ("" if whole else f" L{first}-{last}"),
            "source_ref": rel,
            "lines": [first, last],
            "prompt": _citation_directive(rel, first, last, total) + body,
            "write_artifact": True,
            "feeder": group,
        }
        if head is not None:
            payload["head"] = head
        items.append(
            FeedItem(
                job_id=base_id if whole else f"{base_id}-p{index + 1}",
                repo_slug=repo_slug,
                workflow_type=workflow_type,
                model_tier=model_tier,
                source_ref=rel,
                mtime=mtime,
                payload=payload,
            )
        )
    return items


def code_items(
    repo_root: Path, repo_slug: str, max_chars: int = DEFAULT_MAX_CHARS
) -> list[FeedItem]:
    """Group 4: a spec audit per ``specs/**/spec.md`` and a review per source file."""
    root = Path(repo_root)
    files = _git_files(root)
    head = _git_head(root) if files is not None else None
    # A file edited since head would put code in the prompt that head doesn't have.
    dirty = _git_dirty(root) if head is not None else set()
    if files is None:
        files = _walk(root, CODE_SUFFIXES | {".md"})
    items: list[FeedItem] = []
    for path in files:
        rel_parts = path.relative_to(root).parts
        if not path.is_file() or any(part in SKIP_DIRS for part in rel_parts[:-1]):
            continue
        if path.relative_to(root).as_posix() in dirty:
            continue
        if rel_parts[0] == "specs" and path.name == "spec.md":
            kind = ("spec_audit", "fast_coder")
        elif path.suffix in CODE_SUFFIXES:
            kind = ("code_review", "architect")
        else:
            continue
        items.extend(
            _make_items(root, path, "code", repo_slug, *kind, max_chars=max_chars, head=head)
        )
    return items


def run_feeders(
    db_url: str,
    paths: RuntimePaths,
    repos: Mapping[str, Path | str],
    max_jobs: int = DEFAULT_MAX_JOBS,
) -> dict[str, Any]:
    """Queue every changed input, newest first, up to ``max_jobs``; the rest wait for next feed."""
    bootstrap_home(home=paths.root, db_url=db_url)
    candidates: list[FeedItem] = []
    missing: list[str] = []
    for slug, root in repos.items():
        if not Path(root).is_dir():
            missing.append(slug)  # a checkout that vanished must not read as "nothing changed"
            continue
        candidates.extend(code_items(Path(root), slug))

    db = DatabaseManager(db_url=db_url)
    with db.get_session() as session:
        existing = set(session.scalars(select(ComputeQueueJobModel.job_id)))
    changed = [c for c in candidates if c.job_id not in existing]
    changed.sort(key=lambda c: c.mtime, reverse=True)
    take = changed[: max(0, max_jobs)]

    from alos.swarm.queue import StickyEpochQueue

    queue = StickyEpochQueue(db=db)
    inserted: list[FeedItem] = []
    raced = 0
    for item in take:
        try:
            queue.enqueue(
                job_id=item.job_id,
                repo_slug=item.repo_slug,
                workflow_type=item.workflow_type,
                model_tier=item.model_tier,
                priority=FEED_PRIORITY,
                payload=item.payload,
            )
        except IntegrityError:
            raced += 1  # an overlapping feed queued this id first
            continue
        inserted.append(item)
    by_workflow: dict[str, int] = {}
    for item in inserted:
        by_workflow[item.workflow_type] = by_workflow.get(item.workflow_type, 0) + 1
    return {
        "queued": len(inserted),
        "skipped_unchanged": len(candidates) - len(changed) + raced,
        "deferred": len(changed) - len(take),
        "missing_repos": missing,
        "by_workflow": by_workflow,
        "job_ids": [i.job_id for i in inserted],
    }


def parse_repo_mappings(entries: Sequence[str]) -> dict[str, Path]:
    """Parse ``owner/name=PATH`` arguments."""
    out: dict[str, Path] = {}
    for entry in entries:
        slug, sep, path = entry.partition("=")
        if not sep or not slug.strip() or not path.strip():
            raise ValueError(f"expected SLUG=PATH, got {entry!r}")
        root = Path(path.strip()).expanduser()
        if not root.is_dir():
            raise ValueError(f"repository path for {slug.strip()!r} is not a directory: {root}")
        out[slug.strip()] = root
    return out


def add_feed_arguments(parser: argparse.ArgumentParser) -> None:
    """Arguments shared by the ``feed`` command and the daemon's built-in feed."""
    parser.add_argument(
        "--repo",
        action="append",
        default=[],
        dest="feed_repos",
        metavar="SLUG=PATH",
        help="Repository to feed code jobs from (repeatable)",
    )
    parser.add_argument("--max-jobs", type=int, default=DEFAULT_MAX_JOBS, dest="feed_max_jobs")


def register_feed_parser(sub: Any) -> None:
    """Register the ``feed`` subcommand on an argparse subparsers object."""
    feed_p = sub.add_parser("feed", help="Queue a review or spec audit for every changed repo file")
    add_feed_arguments(feed_p)


def build_feed_fn(
    args: argparse.Namespace, paths: RuntimePaths, db_url: str
) -> Callable[[], dict[str, Any]]:
    """Build a zero-argument callable that runs the feeders with the parsed CLI options.

    Raises:
        ValueError: If a ``--repo`` mapping cannot be parsed.
    """
    repos = parse_repo_mappings(args.feed_repos)
    max_jobs = int(args.feed_max_jobs)

    def _feed() -> dict[str, Any]:
        return run_feeders(db_url, paths, repos=repos, max_jobs=max_jobs)

    return _feed


def run_feed_cli(args: argparse.Namespace, paths: RuntimePaths, db_url: str) -> int:
    """Run the feeders once and print a JSON summary; return 2 on a bad repo mapping."""
    try:
        feed = build_feed_fn(args, paths, db_url)
    except ValueError as exc:
        print(json.dumps({"error": "bad_repo_mapping", "detail": str(exc)}))
        return 2
    print(json.dumps(feed()))
    return 0
