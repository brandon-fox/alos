# Tasks: Local Model Brain

**Input**: `/specs/040-local-model-brain/` (`spec.md`, `plan.md`, `checklists/requirements.md`)

Every task starts with a failing test.

- [x] T001 Write `spec.md`, `plan.md`, `tasks.md` and `checklists/requirements.md`
- [x] T002 [FR-4001, FR-4002] `EmbedderPort`, `OllamaEmbedder` with batching and mock, `cosine` and `top_related`, in `tests/test_local_model_brain.py`
- [x] T003 [FR-4003..FR-4005] Feeder 1 build and collect with the hash state and `Bus/Index/` write boundary; add the `prose` class to the default roster
- [x] T004 [FR-4006..FR-4009] `ChatModelPort`, `chat(format=)`, model-backed `PlanActionUseCase` with fallback, bootstrap wiring
- [ ] T005 VERIFY on the workstation: embedding model pulled, one feeder 1 night on the real vault (SC-002), ten planner queries with mock mode off (SC-001)
- [x] T007 [FR-4010] One composition root: `ALOSStateGraph` and `PlannerNode` take the planner from `alos/config/bootstrap.py`; architecture test bans use case construction elsewhere
- [ ] T006 Spec 029 Task 21: once the other four feeders are ported, retire the swarm-home prototype of feeder 1
