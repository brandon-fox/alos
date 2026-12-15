"""Per-job verdicts: a silent pass is a failure (spec 041 FR-4111..FR-4115).

Pure functions. Source text at the job's head commit comes in through ``read_at_head`` so the
checks never touch git, the queue or the network themselves.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

ReadAtHead = Callable[[str], str | None]

CITE_PATH = re.compile(r"([\w./-]+\.\w+):(\d+)")
CITE_LINE = re.compile(r"\b[Ll]ines?\s+(\d+)")
TICKED = re.compile(r"`([^`\n]{2,120})`")
REQ_ID = re.compile(r"\b(?:FR|NFR|SC|US|AC)-[\w-]+")
STATUS = re.compile(
    r"\b(not built|not verified|built|partial|missing|verified|implemented)\b", re.I
)
BUILT = {"built", "partial", "verified", "implemented"}
NOTHING = re.compile(r"\b(none|nothing found|no (?:findings|issues|bugs|problems))\b", re.I)
PY_BLOCK = re.compile(r"```(?:python|py)?\n(.*?)```", re.S)
MAX_FAILED_SHARE = 0.2
FENCE_LOOKAHEAD = 3
# The feeder numbers rows as ``NNNNN| code``; answers often quote a row with its number.
NUMBERED_ROW = re.compile(r"^\s*\d+\|\s?")
PASSING_STATUS = {"passed", "succeeded", "ok"}


@dataclass(frozen=True)
class JobRecord:
    """One queue row as the scorers see it."""

    job_id: str
    workflow_type: str
    state: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    result: Mapping[str, Any] = field(default_factory=dict)
    last_error: str | None = None


@dataclass(frozen=True)
class Verdict:
    """A job's own verdict and the first check that decided it."""

    verdict: str  # verified | failed | unverified | pending
    check: str
    detail: str = ""


@dataclass(frozen=True)
class Citation:
    """A cited ``path:line`` and the symbols quoted next to it."""

    path: str
    line: int
    symbols: tuple[str, ...]


def _fenced_quote(rows: list[str], start: int) -> tuple[str, ...]:
    """First code line of a fenced block opening within ``FENCE_LOOKAHEAD`` rows of ``start``."""
    for offset, row in enumerate(rows[start : start + FENCE_LOOKAHEAD]):
        if row.lstrip().startswith("```"):
            body = rows[start + offset + 1 : start + offset + 1 + FENCE_LOOKAHEAD]
            code = [r.strip() for r in body if r.strip() and not r.strip().startswith("```")]
            return (code[0],) if code else ()
    return ()


def citations(answer: str, default_path: str | None) -> list[Citation]:
    """Every ``path:line`` citation, and ``Line N`` against the job's own file, per answer line.

    Symbols are the backticked text on the citation's line; a citation with none takes the
    first line of a fenced block that opens just below it, the shape many answers use.
    """
    found: list[Citation] = []
    rows = answer.splitlines()
    for index, text in enumerate(rows):
        symbols = tuple(
            s.strip() for s in TICKED.findall(text) if not CITE_PATH.fullmatch(s.strip())
        ) or _fenced_quote(rows, index + 1)
        paths = CITE_PATH.findall(text)
        found += [Citation(p, int(n), symbols) for p, n in paths]
        if default_path and not paths:
            found += [Citation(default_path, int(n), symbols) for n in CITE_LINE.findall(text)]
    return found


def citation_holds(cite: Citation, read_at_head: ReadAtHead) -> bool:
    """FR-4114: the line exists at head and a cited symbol is on it or within two lines."""
    source = read_at_head(cite.path)
    if source is None or not cite.symbols:
        return False
    lines = source.splitlines()
    if not 1 <= cite.line <= len(lines):
        return False
    window = "\n".join(lines[max(0, cite.line - 3) : cite.line + 2])
    quoted = (NUMBERED_ROW.sub("", sym).split("(")[0].strip() for sym in cite.symbols)
    return any(q and q in window for q in quoted)


def common_failure(job: JobRecord) -> str | None:
    """FR-4112 checks that apply to every job type; the first one that fails is named."""
    res, answer = job.result, str(job.result.get("response", ""))
    expects = job.payload.get("expects") or []
    checks = (
        (job.state != "succeeded", f"queue state {job.state}"),
        (
            "status" in res and str(res.get("status")) not in PASSING_STATUS,
            "inner status not passed",
        ),
        (bool(job.payload.get("write_artifact")) and not res.get("artifact_path"), "no artifact"),
        (not answer.strip(), "empty answer"),
        (res.get("done_reason") == "length", "answer cut off"),
        (any(heading not in answer for heading in expects), "missing expected heading"),
    )
    return next((name for failed, name in checks if failed), None)


def score_review(answer: str, default_path: str | None, read_at_head: ReadAtHead) -> Verdict:
    """FR-4113 and FR-4114: a finding or a nothing-found answer needs citations that hold."""
    cites = citations(answer, default_path)
    good = sum(citation_holds(c, read_at_head) for c in cites)
    if good == 0:
        check = (
            "no evidence of what was checked" if NOTHING.search(answer) else "no checkable citation"
        )
        return Verdict("failed", check, f"0/{len(cites)} citations hold")
    if (len(cites) - good) / len(cites) > MAX_FAILED_SHARE:
        return Verdict("failed", "too many citations fail", f"{good}/{len(cites)} citations hold")
    return Verdict("verified", "citations hold", f"{good}/{len(cites)} citations hold")


def score_spec_audit(answer: str, read_at_head: ReadAtHead) -> Verdict:
    """A row is a requirement id with a status; built-like rows need a citation that holds."""
    rows = [ln for ln in answer.splitlines() if REQ_ID.search(ln) and STATUS.search(ln)]
    if not rows:
        return Verdict("failed", "no audit rows")
    for row in rows:
        status = STATUS.search(row)
        if status and status.group(1).lower() in BUILT:
            cites = citations(row, None)
            if not any(citation_holds(c, read_at_head) for c in cites):
                return Verdict("failed", "built row without a passing citation", row.strip()[:80])
    return Verdict("verified", "audit rows hold", f"{len(rows)} rows")


def score_test_draft(answer: str) -> Verdict:
    """Static check only; ``pytest --collect-only`` belongs to the spec 030 sandbox."""
    blocks = PY_BLOCK.findall(answer)
    if not blocks:
        return Verdict("failed", "no python block")
    try:
        tree = ast.parse("\n\n".join(blocks))
    except SyntaxError:
        return Verdict("failed", "does not parse")
    has_test = any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
        for n in ast.walk(tree)
    )
    if not has_test:
        return Verdict("failed", "no test_ function")
    return Verdict("verified", "parses with a test_ function", "collect-only not run")


def score_job(job: JobRecord, read_at_head: ReadAtHead) -> Verdict:
    """FR-4111: verdict of its own, separate from the queue state."""
    if job.state in ("queued", "leased", "review_pending"):
        return Verdict("pending", job.state)
    failure = common_failure(job)
    if failure:
        return Verdict("failed", failure, (job.last_error or "")[:80])
    answer = str(job.result.get("response", ""))
    workflow = job.workflow_type
    if "review" in workflow:
        return score_review(answer, job.payload.get("source_ref"), read_at_head)
    if workflow == "spec_audit":
        return score_spec_audit(answer, read_at_head)
    if workflow == "test_draft":
        return score_test_draft(answer)
    return Verdict("unverified", "no evidence check for this type")
