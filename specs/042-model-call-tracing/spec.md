# Feature Specification: Model Call Tracing and Request Log

**Feature Branch**: `042-model-call-tracing`

**Created**: 2026-12-12

**Status**: Draft (spec only, nothing built)

**Input**: "Build the observability tracing and logging" from the 2026-12-11 live-eval bug list (B19: the daemon's Ollama has no request log) and the spec 042 tracing proposal (Phoenix plus an OpenTelemetry port).

**Builds on**: [029](../029-local-swarm-dispatcher/spec.md) ("Inference through ports": `InferencePort`, `OllamaHost`), [031](../031-runtime-observability-monitoring/spec.md) (`TelemetryTracer`, timings only), [040](../040-local-model-brain/spec.md) (planner over `ChatModelPort`), [041](../041-prompt-eval-replay/spec.md) (verdicts and prompt version).

**Scope note**: kept areas only (queue 032/037, brain 040, eval 041). No new agents, prompts or models. Adds one optional local service (Phoenix) and one optional dependency group.

## Why

On 2026-12-11 the only record of what the models were asked and what they said was `~/.alos/logs/generation_trace.jsonl`, which `burn.py` writes for queued jobs only and which holds token counts, not text. The daemon runs its own Ollama on `127.0.0.1:11435` with no request log (B19). Planner calls from `alos ask` and dispatcher runs are recorded nowhere. Finding the 16 answers cut off mid-sentence (B2) and the reviews citing lines past end of file (B12) took a hand-written SQL pass over `result_json`.

What exists, checked on `main` at 04995d2:

| Source | Holds | Gap |
| --- | --- | --- |
| `compute_work_queue` (~910 finished jobs) | Prompt in `payload`; answer, model, tokens, `num_ctx`, `fits_context`, `done_reason` in `result_json` | No UI, no latency view, no link to a verdict |
| `generation_trace.jsonl` (spec 039 FR-3917) | One line per queued generate: tokens, timings, `done_reason` | Queue jobs only; no planner, dispatcher or embed calls |
| Dispatcher run folders (029) | Prompt, schema, inputs, `out/<job>.json` | Files only, one run at a time |
| Planner via `OllamaLLMAdapter` (040) | Nothing | In-process, unrecorded |
| `TelemetryTracer` (031) | Span timings, counters, `/metrics` | No prompt or answer; nothing in `alos/swarm` emits spans |

Since the proposal was written, spec 029 part 1 (PR 291) put generate and embed behind `InferencePort`, implemented once by `OllamaHost`. So tracing wraps the port as a decorator, not three call sites.

## Requirements

- **FR-4201**: `ModelTracePort` in `alos/application/ports/outbound.py` has one method, `record(call: ModelCall) -> str | None` (returns a span id when the sink has one). `ModelCall` is a frozen stdlib dataclass in `alos/domain/inference.py`: kind (`ModelCallKind` enum: `generate`, `chat`, `embed`), model, host, prompt or messages, schema sent, answer, prompt and answer tokens, `num_ctx`, `num_predict`, `done_reason`, start time (UTC `datetime`), latency (`timedelta`), error, `job_id`, `workflow_type`, `repo_slug`, prompt version (041 FR-4104, optional).
- **FR-4202**: `TracedInference` wraps any `InferencePort` and `TracedChatModel` wraps any `ChatModelPort`. Each records exactly one `ModelCall` per call, on success and on error, then returns the inner result or re-raises the inner error unchanged. Job context (`job_id`, `workflow_type`, `repo_slug`) is passed by a context manager the caller opens, so the ports' signatures do not change.
- **FR-4203**: Tracing never fails or slows a job. A sink error is caught, counted on `alos_model_trace_dropped_total` through `TelemetryPort`, and dropped. Sink work runs off the call path (a bounded queue with one worker thread; when full, the call is dropped and counted).
- **FR-4204**: `JsonlModelTracer` is the request log (B19). It appends one line per call to `<ALOS_HOME>/logs/model_calls.jsonl`: every `ModelCall` field except prompt, messages and answer text, plus `prompt_sha256`, `prompt_chars` and `answer_chars`. It rotates at 50 MB and keeps 3 files.
- **FR-4205**: `OtelModelTracer` maps a `ModelCall` to one OpenTelemetry span using the GenAI semantic conventions (`gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.finish_reasons`) plus `alos.*` attributes for job context. Prompt and answer text go on the span as `gen_ai.input.messages` and `gen_ai.output.messages` (current GenAI convention, which replaced content events) and as OpenInference `input.value` and `output.value`, which Phoenix shows as the span's input and output. It exports over OTLP/HTTP to `ALOS_TRACE_ENDPOINT`. Its imports are optional: the `trace` dependency group (`opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`); without it, the adapter is not offered and the composition root logs why once.
- **FR-4206**: Wiring lives only in `alos/config/bootstrap.py` and the runtime factory. With `ALOS_MOCK_MODE=true` (the CI default) the sink is `NullModelTracer` and no file or network call is made. Otherwise the sink is the JSONL log, plus OTel when `ALOS_TRACE_ENDPOINT` is set (a fan-out sink). `ALOS_MODEL_LOG=false` turns the JSONL log off.
- **FR-4207**: The queue executor, the dispatcher and the planner get their `InferencePort` or `ChatModelPort` from the composition root, so all three are traced with no tracing code in `alos/swarm`. The only `alos/swarm` change is opening the job-context manager around one executor call.
- **FR-4208**: A call whose `done_reason` is `length` carries `alos.truncated=true`. A planner transport error is recorded on its chat span. A planner reply that arrives but fails validation keeps its raw text on the span; classifying the fallback reason stays with spec 041 FR-4102, and the existing `planner.llm_fallback` counter is unchanged.
- **FR-4209**: `alos trace backfill --since <date>` reads `compute_work_queue` read-only and records one span per finished job with its original timestamps and a deterministic span id from `job_id`, so a rerun adds nothing.
- **FR-4210**: When a span id is known, spec 041's scorer posts each verdict to Phoenix as a span annotation (`annotator_kind=CODE`, label `verified`, `failed` or `unverified`, score, explanation naming the check). Without Phoenix, the verdict stays in 041's results file only.
- **FR-4211**: Everything stays on the workstation. Phoenix binds to loopback with `PHOENIX_DISABLE_MODEL_COST_AUTO_UPDATE=true`, `PHOENIX_ALLOW_EXTERNAL_RESOURCES=false`, its usage telemetry off, and data under `~/.alos/phoenix`. Prompt and answer text never enter the repo, CI logs or the JSONL request log.
- **FR-4212**: `scripts/phoenix.ps1` starts Phoenix from its own venv (`~/.alos/phoenix/venv`) with the FR-4211 settings. Phoenix is never a dependency of the `alos` package.

## Scenarios

```gherkin
Feature: Every model call leaves a record
  Scenario: Request log for a queued job (B19)
    Given ALOS_MOCK_MODE=false and the daemon running
    When it finishes a spec_audit job
    Then model_calls.jsonl gains one line with model, tokens, num_ctx, done_reason, latency and job_id
    And the line holds a prompt hash, not prompt text

  Scenario: Planner calls are no longer dark
    Given ALOS_MOCK_MODE=false and ALOS_TRACE_ENDPOINT pointing at Phoenix
    When I run alos ask "remind me to renew the passport"
    Then one span shows the chat messages, the JSON schema sent and the raw reply
    And a reply that failed validation still shows its raw text

  Scenario: Truncated answers stand out
    Given a job whose reply stopped at num_predict
    When I filter spans by alos.truncated
    Then that job is listed with finish reason length

Feature: History without a rerun
  Scenario: Backfill the queue
    Given about 910 finished jobs in compute_work_queue
    When I run alos trace backfill --since 2026-11-01
    Then each job appears once in Phoenix with its original time
    And running it again adds nothing
    And the queue DB file is byte-identical afterwards

Feature: Verdicts beside the call (spec 041)
  Scenario: A replay verdict lands on the span
    Given a replayed issue_plan job without a Tests first section
    When the 041 scorer runs
    Then the span shows a CODE annotation labelled failed naming the shape check

Feature: Tracing never breaks work
  Scenario: Phoenix is down
    Given Phoenix is stopped and ALOS_TRACE_ENDPOINT is set
    When the daemon runs a job
    Then the job succeeds or fails on its own merits
    And alos_model_trace_dropped_total goes up

  Scenario: The inner call fails
    Given the model host returns HTTP 500
    When a traced generate runs
    Then one record carries the error
    And the caller sees the same exception it would without tracing

  Scenario: CI
    Given ALOS_MOCK_MODE=true
    When the test suite runs
    Then NullModelTracer is used and no file or network call is made
```

## Success criteria

- **SC-4201**: After one burn window, `model_calls.jsonl` has one line per model call the daemon made: its count equals the queue's finished-job count for that window plus planner and feeder calls, within 1%.
- **SC-4202**: The B2 and B12 questions from 2026-12-11 ("which answers were truncated", "which reviews cite lines past end of file") are answered from Phoenix filters in under 5 minutes, without SQL.
- **SC-4203**: Burn-window throughput with tracing on is within 5% of the ledger's week before tracing.

## Kill criteria (Brandon judges on 2027-01-09, with the viability review)

Downgrade to the JSONL log plus Datasette on the queue DB (`uvx datasette ~/.alos/queue/compute_queue.db --immutable`), and remove the OTel adapter and Phoenix, if any holds:

- Phoenix UI opened on fewer than 4 separate days in the two weeks before the check.
- Traces led to fewer than 3 concrete changes (a prompt edit, a model swap, a `num_predict` or `num_ctx` change, a bug filed).
- Port, decorators, both sinks and the importer exceed 350 lines of non-test code, or any slice touches `alos/swarm` beyond the job-context line.
- Phoenix adds more than 1 GB resident RAM, or SC-4203 fails.
- A Phoenix upgrade breaks ingestion more than once before the check.

The JSONL request log (FR-4204) is kept whatever the verdict: it is the B19 fix and costs one file.

## Out of scope

- Fixing B1 and B2 (the queue marks truncated or ungraded answers `succeeded`). That is the output gate, action A4, a separate PR. This spec only makes them visible (FR-4208).
- Extending spec 031's `/traces` endpoint or building any UI.
- Langfuse or any multi-container stack (see plan.md).
- Tracing `EmbedderPort` (feeder 1 batch embeds). Embeds through `InferencePort` are traced.
- Cost tracking: local models have no per-token price.

## Assumptions

- Spec 029 part 2 (the swarm takes `InferencePort` from the composition root) lands before T005. Until then the governor's spinner builds `OllamaHost` itself (`governor.py` `ensure_tier`), and T005 stacks on that PR.
- Spec 041's scorer exists before T008. If 041 is killed, T008 is dropped.
- VERIFY: Phoenix renders GenAI semconv spans without OpenInference attributes (its release notes say it converts them).
- VERIFY: Phoenix 23.x idle RAM and SQLite growth at about 600 spans an hour; set a retention policy if growth passes 1 GB a week.
- VERIFY: the name of Phoenix's own usage-telemetry switch.
