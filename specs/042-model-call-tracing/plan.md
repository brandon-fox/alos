# Implementation Plan: Model Call Tracing and Request Log

**Branch**: `042-model-call-tracing` | **Date**: 2026-12-12 | **Spec**: [spec.md](./spec.md)

## Summary

One port (`ModelTracePort`), two decorators (`TracedInference`, `TracedChatModel`), three sinks (Null, JSONL request log, OTel), wired only in the composition root. Phoenix runs beside ALOS as an optional local trace UI. Slices 1 to 4 put backfilled history in the Phoenix UI; slice 6 closes B19 for live calls. Each slice ships alone.

## Decision: Phoenix plus an OTel port

Question: which store and UI let one person browse every prompt, answer and token count on a gaming PC that also runs the models?

| Option | Runs as | Browse prompts and answers | 041 verdicts in the same view | ALOS code |
| --- | --- | --- | --- | --- |
| A. Phoenix + OTel port (pick) | 1 process, SQLite, own venv | Per span, filter and search | Span annotations (`CODE` kind) | Port, decorators, sinks about 250 lines; importer about 100 |
| B. Langfuse self-hosted | 6 containers incl. ClickHouse and MinIO | Best UI | Scores | Same OTel port; Langfuse ingests OTLP |
| C. Datasette on the queue DB | 1 process, reads existing SQLite | Queued jobs only, as rows | Only if 041 writes a table there | Zero; planner stays dark |
| D. Extend spec 031 tracer + own UI | In daemon | Only what we build | Only what we build | 500+ lines of UI; reinvention |

Pick A. The port speaks OTLP, so moving to B later is an endpoint change. C is the fallback named in the kill criteria. OpenLLMetry's Ollama instrumentation patches the `ollama` package; ALOS calls Ollama over `urllib`, so spans are emitted by hand.

Phoenix costs: Elastic License 2.0 (free to self-host); Python below 3.16 and a large dependency tree, hence its own venv; two outbound calls (model-price fetch, external UI resources) turned off by FR-4211.

## Architecture

```mermaid
flowchart LR
  subgraph callers[Callers, unchanged]
    Q[queue executor]
    D[dispatcher]
    P[PlanActionUseCase]
  end
  subgraph root[Composition root: bootstrap.py]
    TI[TracedInference]
    TC[TracedChatModel]
    F[FanOutTracer]
  end
  Q --> TI
  D --> TI
  P --> TC
  TI --> OH[OllamaHost: InferencePort]
  TC --> OA[OllamaLLMAdapter: ChatModelPort]
  TI -- ModelCall --> F
  TC -- ModelCall --> F
  F --> J[JsonlModelTracer: model_calls.jsonl]
  F --> O[OtelModelTracer]
  O -- OTLP/HTTP --> PX[(Phoenix 127.0.0.1:6006)]
  B[alos trace backfill] -- read-only --> DB[(compute_work_queue)]
  B --> O
  S[041 scorer] -- annotations --> PX
```

## Source layout

| File | Change | Slice |
| --- | --- | --- |
| `alos/domain/inference.py` | `ModelCall` dataclass (with `truncated`) | 1 |
| `alos/application/ports/outbound.py` | `ModelTracePort` | 1 |
| `alos/adapters/outbound/tracing/decorators.py` | `TracedInference`, `TracedChatModel`, job-context manager, background worker | 1 |
| `alos/adapters/outbound/tracing/sinks.py` | `NullModelTracer`, `JsonlModelTracer`, `FanOutTracer` | 5 |
| `alos/config/bootstrap.py`, runtime factory | Wiring per FR-4206 | 6 |
| `alos/swarm/queue.py` | One job-context line around the executor call | 6 |
| `alos/adapters/outbound/tracing/otel.py` | `OtelModelTracer` | 2 |
| `pyproject.toml` | `trace` dependency group | 2 |
| `scripts/phoenix.ps1`, `docs/observability.md` | Phoenix start script and runbook | 3 |
| `alos/cli` trace subcommand | `alos trace backfill` | 4 |
| 041 scorer | Annotation post | 7 |

## Delivery slices

Each slice is one PR under 300 changed lines, tests first. The order puts a browsable UI first: the point of this spec is seeing and tracking model calls beyond command-line logs.

1. Port and `ModelCall` (T002). No wiring, no behaviour change.
2. OTel adapter and the `trace` dependency group (T006).
3. Phoenix start script and runbook (T007).
4. Backfill importer (T008). First UI milestone: the ~910 queued jobs are browsable in Phoenix, with truncated answers filterable, before any live path changes.
5. JSONL request log sink (T003).
6. Wiring for planner and dispatcher (T004), then the queue executor (T005, stacks on spec 029 part 2). Live calls now reach the UI and the log; closes B19.
7. 041 verdict annotations (T009, blocked on 041's scorer).

Zero-build view until slice 4 lands: `uvx datasette ~/.alos/queue/compute_queue.db --immutable` (queued jobs only, as table rows).

## Constitution check

- Hexagonal rings: the port lives in `application`, sinks and decorators in `adapters`, wiring in `config`. `tests/meta/test_hexagonal_boundaries.py` must stay green.
- Local-first: no outbound network beyond loopback; Null sink in CI.
- No prompt text in the repo, CI logs or the JSONL log.
