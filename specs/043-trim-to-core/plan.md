# Implementation Plan: Trim ALOS to Core

**Branch**: `docs/043-trim-to-core` | **Date**: 2026-12-13 | **Spec**: [spec.md](./spec.md)

## Summary

Delete code with no live caller, in layers small enough for `pr-size`, so each layer can be reverted alone. No new code except a thinner `cli.py`. The stage 1 dispatcher stays: feeder 1 depends on it (FR-4301).

## Layers (each a PR whose base is the layer below)

| Layer | Branch | FR | Content |
| --- | --- | --- | --- |
| 0 | `docs/043-trim-to-core` | all | This spec and ADR 0028 |
| 1 | `refactor/043-cut-build-executor` | FR-4302 | Delete `alos/swarm/build/` and its tests; remove queue hooks into it |
| 2 | `refactor/043-cut-life-os` | FR-4303 | Delete crews, engine, core, memory, use cases, planner; thin `cli.py` |
| 3 | `refactor/043-cut-rust` | FR-4304 | `crates/`, `alos/native`, rust CI job, maturin |
| 4 | `refactor/043-sqlite-only` | FR-4305 | Alembic, Postgres deps, four models; SQLite default URL |
| 5 | `refactor/043-cut-observability` | FR-4306 | `alos/logs`, tracing, audit, MCP gateways |
| 6 | `ci/043-trim-workflows` | FR-4307 | Workflows and behave suites |
| 7 | `refactor/043-cut-n8n` | FR-4308 | n8n client, adapters, loops, `workflows.example` |

A layer that would exceed 600 changed lines splits in two.

## Test Strategy

Deletion layers remove the tests of what they delete. Each layer must keep `ruff`, `mypy` and the remaining pytest suite green. The kept modules' tests (queue, governor, sensors, backlog/burn, code feeder, brain feeder, sandbox, runtime, Ollama host, inference ports, eval verdicts, contention stress) are the regression net. The daemon start scenario is verified on the workstation after layers 3 and 5 (VERIFY).

## Constitution Gate

Simplification only; no new dependency, service or port. `AgentRunnerPort` already exists for the OpenClaw seam.
