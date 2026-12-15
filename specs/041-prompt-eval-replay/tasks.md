# Tasks: Prompt Eval and Replay

**Input**: `/specs/041-prompt-eval-replay/` (`spec.md`, `plan.md`, `checklists/requirements.md`)

Every task starts with a failing test. Nothing here is started until the maintainer accepts the spec.

- [x] T001 Write `spec.md`, `plan.md`, `tasks.md` and `checklists/requirements.md`
- [ ] T002 [FR-4101, FR-4102] Case and result types and the planner scorer; seed `planner.jsonl` with the ten 2026-12-11 queries; fallback-is-never-a-hit test
- [ ] T003 [FR-4103, FR-4104] `today` argument on the planner prompt; prompt version hash
- [ ] T004 [FR-4107, FR-4109] Results JSONL, `alos eval run planner` with the SC-001 exit code, `alos eval report`
- [ ] T005 [FR-4105, FR-4110] Read-only queue replay with finished, fits-context, latency and shape checks; fixture DB test proves no writes
- [ ] T006a [FR-4101, FR-4102] Feeder 1 golden suite: `feeder1.jsonl` cases, its pure scorer (schema-valid, expected tags, `context_overflow`) and `alos eval run feeder1`
- [x] T006b [FR-4101, FR-4102] Code review golden suite: `tests/evals/cases/code_review.jsonl` (10 real files, one planted bug each), `python -m alos.evals.golden_review --model M`; a catch is a holding citation within 2 lines of the planted line. Feed gate: 7/10. Kill (maintainer judges): no workstation model reaches 7/10 in two tries, so local code review is dropped and the daemon keeps only verifiable work.
- [ ] T006 [FR-4106] Run-folder replay with the `context_overflow` pre-check
- [ ] T008 [FR-4111..FR-4116] Per-job verdict: common failure checks, citation checker at `head` (inferred from `created_at` when missing), `pytest --collect-only` only through the spec 030 sandbox, the per-type evidence table, and the report columns; one failing test per scenario in "A silent pass is a failure"
  - Partial (2026-12-12): `alos/evals/scoring.py` and `alos/evals/replay.py` (`python -m alos.evals.replay`) cover the common failures, `nothing found` rule, citation checker at `head` (inferred from `created_at`), review, `spec_audit` and static `test_draft` checks, and the report columns. Still open: `pytest --collect-only` through the spec 030 sandbox, and the `issue_plan`, `task_patch`, `build` diff, `bugfix` and `security_audit` checks (those types score `unverified`).
- [ ] T007 VERIFY on the workstation: SC-4101 (reproduce 7/10, 3/10, 0.20), SC-4102 (two models under 10 minutes), SC-4103 (shape check against the maintainer's read of 10 answers), SC-4104 (score the 2026-12-12 dogfood batch)
