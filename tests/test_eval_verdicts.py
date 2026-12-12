"""Spec 041 T008: "A silent pass is a failure" scenarios (FR-4111..FR-4116)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from alos.evals.replay import infer_head, load_jobs, render_report
from alos.evals.scoring import JobRecord, score_job

QUEUE_PY = {475: "        record_ledger_entry(session, snapshot)"}
SOURCES = {
    "alos/swarm/queue.py": "\n".join(QUEUE_PY.get(i, f"line {i}") for i in range(1, 600)),
    "alos/swarm/burn.py": "\n".join(f"line {i}" for i in range(1, 400)),
}


def read_at_head(path: str) -> str | None:
    return SOURCES.get(path)


def job(workflow: str, answer: str, result: dict[str, object] | None = None) -> JobRecord:
    merged: dict[str, object] = {"response": answer, "done_reason": "stop", **(result or {})}
    return JobRecord(
        job_id=f"j-{workflow}",
        workflow_type=workflow,
        state="succeeded",
        payload={"source_ref": "alos/swarm/queue.py"},
        result=merged,
    )


def test_build_that_escalated_is_not_a_success() -> None:
    verdict = score_job(job("build", "diff", result={"status": "escalated"}), read_at_head)
    assert (verdict.verdict, verdict.check) == ("failed", "inner status not passed")


def test_review_that_found_nothing_and_checked_nothing() -> None:
    verdict = score_job(job("code_review", "Nothing found. No issues."), read_at_head)
    assert (verdict.verdict, verdict.check) == ("failed", "no evidence of what was checked")


def test_review_that_found_nothing_after_real_checks() -> None:
    answer = "Nothing found.\n- Checked alos/swarm/queue.py:475 `record_ledger_entry` commits once."
    assert score_job(job("code_review", answer), read_at_head).verdict == "verified"


def test_invented_citation_does_not_count_as_evidence() -> None:
    answer = "| FR-001 | built | alos/swarm/burn.py:9000 `burn` |"
    verdict = score_job(job("spec_audit", answer), read_at_head)
    assert verdict.verdict == "failed"
    assert verdict.check == "built row without a passing citation"


def test_truncated_answer_fails_whatever_its_text() -> None:
    answer = "Checked alos/swarm/queue.py:475 `record_ledger_entry`."
    verdict = score_job(job("code_review", answer, result={"done_reason": "length"}), read_at_head)
    assert (verdict.verdict, verdict.check) == ("failed", "answer cut off")


def test_test_draft_that_does_not_parse() -> None:
    answer = "```python\ndef test_x(:\n    pass\n```"
    verdict = score_job(job("test_draft", answer), read_at_head)
    assert (verdict.verdict, verdict.check) == ("failed", "does not parse")


def test_audit_with_no_content() -> None:
    verdict = score_job(job("spec_audit", "Audit complete."), read_at_head)
    assert (verdict.verdict, verdict.check) == ("failed", "no audit rows")


def test_unknown_type_is_unverified() -> None:
    assert score_job(job("haiku", "a poem"), read_at_head).verdict == "unverified"


def test_line_citation_that_misses_the_symbol_fails() -> None:
    answer = "- Line 12: `record_ledger_entry` is unguarded.\n- Line 475: `record_ledger_entry` ok."
    verdict = score_job(job("code_review", answer), read_at_head)
    assert verdict.verdict == "failed"
    assert verdict.check == "too many citations fail"


def test_job_without_head_is_checked_at_inferred_main(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def fake_git(args: list[str]) -> str:
        calls.append(args)
        return "abc1234\n"

    head, inferred = infer_head({}, "2026-12-12 07:07:57.2", fake_git)
    assert (head, inferred) == ("abc1234", True)
    assert "--before=2026-12-12T07:07:57+00:00" in calls[0]
    assert infer_head({"head": "def5678"}, "2026-12-12 07:07:57", fake_git) == ("def5678", False)


def _queue_db(path: Path, rows: list[tuple[str, str, str, dict[str, object]]]) -> str:
    con = sqlite3.connect(path)
    con.execute(
        "create table compute_work_queue (job_id text, workflow_type text, state text, "
        "payload json, result_json json, last_error text, created_at text, updated_at text)"
    )
    for job_id, workflow, state, result in rows:
        con.execute(
            "insert into compute_work_queue values (?,?,?,?,?,?,?,?)",
            (
                job_id,
                workflow,
                state,
                json.dumps({}),
                json.dumps(result),
                None,
                "2026-12-12 07:00:00",
                "2026-12-12 07:10:00",
            ),
        )
    con.commit()
    con.close()
    return path.as_posix()


def test_fast_batch_is_reported_honestly(tmp_path: Path) -> None:
    db = _queue_db(
        tmp_path / "q.db",
        [
            (
                "a",
                "code_review",
                "succeeded",
                {"response": "Nothing found.", "done_reason": "stop"},
            ),
            ("b", "code_review", "succeeded", {"response": "", "done_reason": "stop"}),
            ("c", "spec_audit", "escalated", {}),
        ],
    )
    before = (tmp_path / "q.db").read_bytes()
    jobs = load_jobs(db, since="2026-12-12 07:05:00")
    assert (tmp_path / "q.db").read_bytes() == before
    verdicts = [score_job(j, read_at_head) for j in jobs]
    report = render_report(jobs, verdicts)
    assert "| code_review | 2 | 0 | 2 | 0 | 0% | no evidence of what was checked |" in report
    assert "| ALL | 2 | 0 | 3 | 0 | 0% |" in report
