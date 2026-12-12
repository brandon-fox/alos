# Implementation Tasks: Local Swarm Dispatcher

## Stage 1: one run

- [x] **Task 1**: Draft `spec.md` and `plan.md`
- [x] **Task 2**: Measure concurrent slots per model on a stock and a dispatcher-owned Ollama server
- [x] **Task 3**: Implement `alos/swarm/dispatcher.py` (phases, budgets, schema gate, resume, early abort, contention gate, ledger line)
- [x] **Task 4**: First real run: index 47 feature specifications on three models; record results in `docs/swarm.md`
- [x] **Task 5**: Fix the orphaned runner found by that run (kill the server's process tree)
- [x] **Task 6**: Unit tests in `tests/test_swarm_dispatcher.py` with a fake model client
- [x] **Task 7**: `scripts/swarm/bench_slots.py` to reproduce the slot measurements
- [ ] **Task 8**: Golden sets for the `classify` and `tag` classes (quality floor per class)
- [ ] **Task 9**: Confirm a detached run outlives the session that started it
- [ ] **Task 10**: Embeddings class (different endpoint)

## Stage 2: standing loop

- [ ] **Task 11**: Queue format and the standing loop
- [ ] **Task 12**: Hourly capacity ledger
- [ ] **Task 13**: Merge cap for work that opens pull requests (specified in [spec 039](../039-self-correcting-build-executor/spec.md) FR-3912)
- [ ] **Task 14**: First-ADE compliance check as the acceptance gate for code changes (specified in [spec 039](../039-self-correcting-build-executor/spec.md) FR-3904)
- [ ] **Task 15**: Cloud overflow lane, once one is shown to run headless

## Stage 3: feeders and the vault bus

- [x] **Task 16**: Draft the stage 3 section of `spec.md`
- [x] **Task 17**: Show a cloud lane runs headless (Antigravity CLI print mode)
- [x] **Task 18**: Prototype the five feeders, the bus collector and the nightly loop outside the repository
- [x] **Task 19**: Score the `prose` class on the eval-facts set
- [ ] **Task 20**: Run the test drafts from the 2026-11-09 night in the spec 030 sandbox before any new drafts are generated
- [ ] **Task 21**: Move the feeders into `alos/swarm/` with unit tests, after a week of nights
  - 2026-12-12: the prototype was not found on the swarm machine. Group 4 (code) rebuilt from this spec as `alos/swarm/code_feeder.py`, wired into the queue daemon (`feed`, `daemon --feed-every-s`). Group 1 (brain) is separate work; groups 2, 3 and 5 not built
  - 2026-12-12: code feeder prompts now number every line, ask for `path:line` citations, record `head`, skip code files under 8 non-blank lines and chunk long files instead of cutting them (spec 041 FR-4114).
