# Tasks: Model Call Tracing and Request Log

**Input**: `/specs/042-model-call-tracing/` (`spec.md`, `plan.md`, `checklists/requirements.md`)

Every task starts with a failing test in `tests/test_sdd_bdd_features.py` or its own test module, and a scenario in `tests/features/model_call_tracing.feature`. Nothing here is started until the maintainer accepts the spec. One task is one PR under 300 changed lines. Work them in the order listed: the UI with backfilled history (T002, T006, T007, T008) comes before the live wiring, because visualizing the calls is the point of this spec.

- [x] T001 Write `spec.md`, `plan.md`, `tasks.md` and `checklists/requirements.md`
- [x] T002 [FR-4201, FR-4202, FR-4203, FR-4208] `ModelCall` (with `truncated`), `ModelTracePort`, `TracedInference`, `TracedChatModel`, job-context manager, bounded background worker; tests: one record per call, error re-raised unchanged, a raising sink never reaches the caller, full queue drops and counts, `truncated` on `length`
- [ ] T006 [FR-4205] `OtelModelTracer` with GenAI semantic conventions; `trace` dependency group; `ModelCall.truncated` maps to `alos.truncated` so backfilled spans filter by it; adapter skipped with one log line when the group is absent; test against an in-memory span exporter
- [ ] T007 [FR-4211, FR-4212] `scripts/phoenix.ps1` (own venv, loopback, price fetch, external resources and usage telemetry off, data under `~/.alos/phoenix`) and a runbook section in `docs/observability.md`
- [ ] T008 [FR-4209] `alos trace backfill --since`: read-only, deterministic span ids, original timestamps; fixture DB test proves no writes and an idempotent rerun
- [ ] T003 [FR-4204, FR-4206 Null part] `NullModelTracer`, `JsonlModelTracer` with 50 MB x 3 rotation, `FanOutTracer`; tests: no prompt or answer text in the line, prompt hash present, `truncated` in the line
- [ ] T004 [FR-4206, FR-4207] Wire the sinks in `bootstrap.py` and the runtime factory; mock mode gets Null; `ALOS_MODEL_LOG=false` turns the log off; planner gets `TracedChatModel`. Closes B19 for `alos ask` and the dispatcher
- [ ] T005 [FR-4207] Queue executor and governor spinner take the traced `InferencePort`; one job-context line in `queue.py`. Stacks on spec 029 part 2
- [ ] T009 [FR-4210] 041 scorer posts verdicts as `CODE` span annotations when a span id is known. Blocked on spec 041 T008
- [ ] T010 VERIFY on the workstation: Phoenix RAM and SQLite growth, GenAI spans render, usage-telemetry switch name, SC-4201 to SC-4203, B2 and B12 found from filters
