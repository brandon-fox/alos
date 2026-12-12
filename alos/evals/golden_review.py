"""Code review golden set: real repo files with one planted bug each (spec 041 FR-4101, FR-4102).

Each case names a file, one exact source line and its buggy replacement. The runner plants the
bug, builds the prompt the daemon would send for that file (code feeder rows, burn directive),
asks one model, and counts a catch when a citation that holds lands within ``TOLERANCE`` lines
of the planted line, from an answer with at most ``SPRAY_LIMIT`` such citations. The
code_review feed comes back only for a model that catches ``FEED_GATE`` of the cases.

Run on the workstation (needs Ollama; reads files at ``--ref`` through git):
    uv run python -m alos.evals.golden_review --model gemma4:12b [--ref origin/main]
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from alos.evals.replay import git_runner, reader_at
from alos.evals.scoring import JobRecord, citation_holds, citations, score_job

CASES = Path(__file__).resolve().parents[2] / "tests" / "evals" / "cases" / "code_review.jsonl"
TOLERANCE = 2
# An answer that cites most of the file would "catch" any bug by chance; past this many holding
# citations it is a line dump, not a finding.
SPRAY_LIMIT = 10
FEED_GATE = 7
SUITE = "code_review_golden"

Generate = Callable[[str], tuple[str, str | None]]  # prompt -> (answer, done_reason)
ReadSource = Callable[[str], str | None]


@dataclass(frozen=True)
class GoldenCase:
    """One planted bug: ``old`` is an exact, unique source line and ``new`` replaces it."""

    id: str
    path: str
    old: str
    new: str
    bug: str


@dataclass(frozen=True)
class GoldenResult:
    """How one case scored: caught, the spec 041 verdict, and the planted line."""

    id: str
    line: int
    caught: bool
    verdict: str
    check: str
    done_reason: str | None
    answer: str


def load_cases(path: Path = CASES) -> list[GoldenCase]:
    """Read the JSONL cases; blank lines are skipped."""
    rows = path.read_text(encoding="utf-8").splitlines()
    return [GoldenCase(**json.loads(row)) for row in rows if row.strip()]


def plant(source: str, case: GoldenCase) -> tuple[str, int]:
    """Return the source with the bug planted and its 1-based line number.

    Raises ValueError when ``old`` is not exactly one line of the file: the case needs updating.
    """
    lines = source.split("\n")
    hits = [i for i, line in enumerate(lines) if line == case.old]
    if len(hits) != 1:
        raise ValueError(
            f"{case.id}: expected 1 line equal to 'old' in {case.path}, got {len(hits)}"
        )
    lines[hits[0]] = case.new
    return "\n".join(lines), hits[0] + 1


def review_prompt(case: GoldenCase, source: str) -> str:
    """The prompt the daemon sends for this file: feeder rows inside the burn directive."""
    from alos.swarm.burn import _compose_burn_prompt
    from alos.swarm.code_feeder import DEFAULT_MAX_CHARS, _make_items
    from alos.swarm.queue import LeasedJob

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root / case.path
        target.parent.mkdir(parents=True)
        target.write_text(source, encoding="utf-8", newline="\n")
        items = _make_items(
            root, target, "code", "alos", "code_review", "architect", DEFAULT_MAX_CHARS, None
        )
    if len(items) != 1:
        raise ValueError(f"{case.id}: file must fit one feeder chunk, got {len(items)}")
    item = items[0]
    job = LeasedJob(
        job_id=item.job_id,
        repo_slug="brandon-fox/alos",
        workflow_type=item.workflow_type,
        model_tier=item.model_tier,
        priority=30,
        requires_merge=False,
        allow_cloud_overflow=False,
        payload=item.payload,
        checkpoint_ns=None,
        state="leased",
        attempts=1,
        max_attempts=3,
    )
    return _compose_burn_prompt(job)


def grade(case: GoldenCase, planted: str, line: int, answer: str, done: str | None) -> GoldenResult:
    """A catch is a citation that holds on the planted source within TOLERANCE of the bug."""

    def read(path: str) -> str | None:
        return planted if path == case.path else None

    held = [
        c for c in citations(answer, case.path) if c.path == case.path and citation_holds(c, read)
    ]
    caught = len(held) <= SPRAY_LIMIT and any(abs(c.line - line) <= TOLERANCE for c in held)
    job = JobRecord(
        case.id,
        "code_review",
        "succeeded",
        {"source_ref": case.path},
        {"response": answer, "done_reason": done},
    )
    verdict = score_job(job, read)
    return GoldenResult(case.id, line, caught, verdict.verdict, verdict.check, done, answer)


def run(cases: Sequence[GoldenCase], read: ReadSource, generate: Generate) -> list[GoldenResult]:
    """Plant, prompt and grade every case in order."""
    results = []
    for case in cases:
        source = read(case.path)
        if source is None:
            raise ValueError(f"{case.id}: {case.path} not found")
        planted, line = plant(source, case)
        answer, done = generate(review_prompt(case, planted))
        results.append(grade(case, planted, line, answer, done))
    return results


def render(results: Sequence[GoldenResult], model: str) -> str:
    """Per-case table and the feed gate line."""
    rows = ["| case | line | caught | verdict | check |", "|---|---|---|---|---|"]
    for r in results:
        rows.append(
            f"| {r.id} | {r.line} | {'yes' if r.caught else 'no'} | {r.verdict} | {r.check} |"
        )
    caught = sum(r.caught for r in results)
    gate = "PASS" if caught >= FEED_GATE else "FAIL"
    rows.append(f"\n{model}: caught {caught}/{len(results)} (gate {FEED_GATE}): {gate}")
    return "\n".join(rows) + "\n"


def ollama_generate(model: str, max_tokens: int, timeout_s: float) -> Generate:
    """Same options as a daemon burn job: no thinking, ``max_tokens`` answer budget."""
    from alos.adapters.outbound.llm.ollama_host import OllamaHost
    from alos.swarm.queue import _fitting_num_ctx

    host = OllamaHost()

    def generate(prompt: str) -> tuple[str, str | None]:
        # 8192 is the smallest context the daemon loads a tier with; grow it to fit like the daemon.
        opts = {"num_predict": max_tokens, "num_ctx": _fitting_num_ctx(8192, prompt, max_tokens)}
        reply = host.generate(model, prompt, options=opts, timeout=timeout_s, think=False)
        return reply.text.strip(), reply.done_reason

    return generate


def main(argv: Sequence[str] | None = None) -> int:
    """Run the golden set against one model, print the table, append to results.jsonl."""
    parser = argparse.ArgumentParser(prog="python -m alos.evals.golden_review")
    parser.add_argument("--model", required=True)
    parser.add_argument("--ref", default="HEAD", help="git ref the original files are read at")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--max-tokens", type=int, default=1800, help="daemon burn default")
    parser.add_argument("--timeout-s", type=float, default=300.0)
    parser.add_argument("--home", default=os.environ.get("ALOS_HOME", str(Path.home() / ".alos")))
    args = parser.parse_args(argv)
    git = git_runner(Path(args.repo))
    commit = git(["rev-parse", args.ref]).strip()
    generate = ollama_generate(args.model, args.max_tokens, args.timeout_s)
    results = run(load_cases(), reader_at(git, commit), generate)
    print(render(results, args.model))
    out = Path(args.home) / "evals" / "results.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "suite": SUITE,
        "model": args.model,
        "commit": commit,
        "max_tokens": args.max_tokens,
        "cases": len(results),
        "caught": sum(r.caught for r in results),
        "results": [asdict(r) for r in results],
    }
    with out.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")
    return 0 if line["caught"] >= FEED_GATE else 1


if __name__ == "__main__":
    raise SystemExit(main())
