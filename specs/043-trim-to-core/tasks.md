# Tasks: Trim ALOS to Core

**Input**: `/specs/043-trim-to-core/` (`spec.md`, `plan.md`, `checklists/requirements.md`)

One task is one stacked PR. Deletions remove their own tests; the kept suite must stay green.

- [x] T001 Write `spec.md`, `plan.md`, `tasks.md`, `checklists/requirements.md` and ADR 0028
- [x] T002 [FR-4301] Keep the stage 1 dispatcher (feeder 1 drains through it); no change
- [ ] T003 [FR-4302] Delete the 039 build executor
- [ ] T004 [FR-4303] Delete the life-OS scope; thin `cli.py`
- [ ] T005 [FR-4304] Delete the Rust core
- [ ] T006 [FR-4305] SQLite only
- [ ] T007 [FR-4306] Delete telemetry, tracing, audit and MCP gateways
- [ ] T008 [FR-4307] Trim CI workflows and behave suites
- [ ] T009 [FR-4308] Delete n8n code
- [ ] T010 VERIFY on the workstation: daemon start and inbox enqueue after T004 and T006
