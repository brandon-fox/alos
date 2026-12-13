# Feature Specification: Trim ALOS to Core

**Feature Branch**: `docs/043-trim-to-core`

**Created**: 2026-12-13

**Status**: Draft (spec only; deletions ship as a stack of PRs)

**Input**: Maintainer decision 2026-12-13: "Converge to OpenClaw and trim and reduce ALOS to what the bare necessities are." Follows the 2026-12-12 viability review.

**Builds on**: [029](../029-local-swarm-dispatcher/spec.md) (`AgentRunnerPort`), [032](../032-preemptible-compute-governor/spec.md), [037](../037-backlog-staging-and-burn/spec.md), [040](../040-local-model-brain/spec.md) (feeder 1 only), [041](../041-prompt-eval-replay/spec.md).

**Supersedes**: 002, 003, 004, 006-009, 011-014, 016-021, 039 and the unbuilt parts of 042. Those specs stay in `specs/` as history and are frozen.

## Why

ALOS is about 14.5k lines of Python, 1.3k lines of Rust, 3.9k lines of behave suites and 13 CI workflows. Only the swarm queue, the preemptible governor, the ledger, burn and the feeders run on the workstation. The rest (life-OS planner, CrewAI crews, LangGraph loop, n8n client, MCP gateways, Rust core, Postgres migrations, build executor) has no live caller.

OpenClaw becomes the agent layer. It ships its own scheduler, sandbox and tool policy (docs.openclaw.ai, read 2026-12-13). What only ALOS does is: do not run while the maintainer is using the machine (GPU/RAM gate and preemption), and find work (feeders). Everything else goes.

## Keep

| Path | Purpose |
| --- | --- |
| `alos/swarm/queue.py`, `governor.py`, `sensors.py`, `burn.py`, `backlog.py`, `sandbox.py` | Queue, gate, preemption, ledger, weekly burn |
| `alos/swarm/code_feeder.py`, `feeders.py` | Code feeder; spec 040 feeder 1 |
| `alos/swarm/dispatcher.py` | Stage 1 run-folder executor; feeder 1 writes run folders that it drains |
| `alos/runtime.py`, `alos/db/` (queue and ledger models) | Home paths, lock, SQLite store |
| `alos/adapters/outbound/llm/ollama_host.py`, `ollama_embedder.py`, `_http.py` | One Ollama on `:11434` |
| `alos/domain/inference.py`, `domain/services/similarity.py`, `application/ports/swarm.py`, `config/swarm.py`, `config/settings.py` | Ports; `AgentRunnerPort` is the OpenClaw seam |
| `alos/evals/` | Golden-set gate for the code feeder |
| `alos/cli.py` (thin) | `alos --home ~/.alos daemon` and `enqueue` keep working |

## Scenarios

**Feature**: ALOS reduced to the idle-gated queue

**Scenario**: the daemon still starts on the workstation
- Given the trimmed package is installed into the runtime venv
- When the scheduled task runs `alos --home ~/.alos daemon`
- Then it opens the existing SQLite queue and writes an hourly ledger row

**Scenario**: the inbox bridge still enqueues
- Given a JSON job file in `~/.alos/inbox`
- When the ingest script runs `alos --home ~/.alos enqueue --file <path>`
- Then the job is queued

**Scenario**: nothing imports cut code
- Given every layer of the stack is merged
- When `uv sync` and the full pytest run on `main`
- Then `crewai`, `langgraph`, `mcp`, `psycopg` and `maturin` are absent from `uv.lock` and the suite passes

**Scenario**: OpenClaw runs a queued job (only after the trial passes)
- Given an OpenClaw runner of at most 150 lines registered in `config/swarm.py`
- When the governor opens the gate
- Then the job runs through `openclaw agent exec` and is preempted when the maintainer starts a game

## Functional Requirements

- **FR-4301**: The stage 1 run-folder dispatcher (`alos/swarm/dispatcher.py`) stays, because feeder 1 writes run folders that only it drains. Removing it waits for feeder 1 to enqueue into the queue instead (not in this spec).
- **FR-4302**: The spec 039 build executor (`alos/swarm/build/`) and its tests are removed.
- **FR-4303**: The life-OS scope is removed: `alos/crews`, `alos/engine`, `alos/core`, `alos/memory`, `alos/application/use_cases`, the planner and `alos ask`. `alos/cli.py` keeps only the commands the daemon and the inbox bridge use.
- **FR-4304**: The Rust core (`crates/`, `alos/native`) and its CI job are removed.
- **FR-4305**: SQLite is the only store; Alembic, Postgres drivers and the four non-queue models are removed.
- **FR-4306**: Telemetry, tracing, audit and MCP gateway modules are removed.
- **FR-4307**: CI keeps lint, types, tests, security, `pr-governance`, `pr-size` and auto-merge; benchmark, release, spec-analyzer, code-review-bot and matrix workflows and the behave suites are removed.
- **FR-4308**: The n8n client, adapters and loops are removed (approved 2026-12-13). The live n8n stack and the inbox bridge are not touched.
- **FR-4309**: Each layer is its own PR, one concern, stacked per GIT_WORKFLOW.md section 7.

## Kill Criteria (judged by the maintainer)

- **K1 OpenClaw out**: the one-evening trial fails, or it needs the sandbox off, network on, or a mount wider than a throwaway clone. Then the runner stays empty; the trim stands.
- **K2 Trim stalls**: layers for FR-4302 and FR-4303 are not merged by 2026-12-27. Stop there.
- **K3 Regression**: the daemon does not start on the workstation after a layer and is not fixed in one evening. Revert that layer.
- **K4 ALOS out** (2027-01-09): if OpenClaw's scheduler plus an idle check under 100 lines gates and feeds work for two weeks, archive ALOS.

## Out of Scope

An OpenClaw runner before the trial passes; porting the planner to OpenClaw skills; vault access for OpenClaw; changes to the live n8n stack.
