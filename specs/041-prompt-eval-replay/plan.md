# Implementation Plan: Prompt Eval and Replay

**Branch**: `041-prompt-eval-replay` | **Date**: 2026-12-12 | **Spec**: [spec.md](./spec.md)

## Summary

Promote the 2026-12-11 eval script to a small in-repo harness: JSONL golden cases, pure scorers, a read-only replay over the queue DB and feeder run folders, and one results JSONL with a report command. No new dependency.

## Decision: build small in repo, do not adopt a framework

Question: does an existing eval tool beat a small pytest-style harness for this job?

Why it is close: the scorers ALOS needs are exact matches, substring checks, schema validity and token counts. None needs an LLM judge, a hosted service or a UI. The data sources (queue DB rows, dispatcher run folders) are ALOS formats, so an adapter is needed whichever tool runs them. The 2026-12-11 script already does the planner half in about 100 lines.

| Option | State (checked 2026-12-12) | For | Against |
| --- | --- | --- | --- |
| In-repo harness (pick) | n/a | No new deps; uses the real `BootstrapContainer`, queue DB and run folders; scorers are plain functions testable in CI | Report is a text table; we own about 300 lines |
| pydantic-evals | 2.81.0, MIT, Dec 2026 | `Dataset`/`Case`/`Evaluator` map one to one onto FR-4101/4102; pydantic is already a dep | Pins `pydantic-ai-slim` at its own version plus `logfire-api` and OpenTelemetry API; reports richest with Logfire |
| Inspect AI (UK AISI) | 0.3.297, MIT, Python >= 3.11, Dec 2026 | Built-in Ollama provider; strong log viewer for side-by-side model runs | Heavy install (boto3, s3fs, fastapi, numpy and more); built for benchmark tasks, not replaying our own rows |
| promptfoo | Node CLI; OpenAI announced its acquisition 2026-03-09 and said it stays open source | Ollama provider, JSON-schema assertions, model matrix in YAML | Adds a Node toolchain to a Python repo; roadmap now set by a cloud model vendor |
| DeepEval | Active | pytest-native | Centred on LLM-judge metrics; pushes its hosted platform; little use for exact-match scoring |
| Langfuse datasets | v4, self-hostable | Datasets plus experiments plus traces | Self-hosting needs Postgres, ClickHouse, Redis and blob storage: a second stack on the workstation for one user |
| OpenAI evals (repo) | VERIFY: activity has moved to OpenAI's hosted Evals API | Registry pattern | Built around OpenAI's API; not local-first |

Recommendation: build in repo. Upgrade path: if the harness passes about 400 lines (kill criterion) or side-by-side review of more than three models becomes a weekly need, move the suites to pydantic-evals, which keeps cases in Python and needs no server. Inspect is the second choice if a log viewer matters more than install size.

```gherkin
Given the in-repo harness exists and the planner suite has run on two models
When the maintainer reads "alos eval report planner"
Then the maintainer can pick the planner model or call the spec 040 kill line without opening a script
```

Decide by: 2026-12-19, so the harness can run at least three times before the 2027-01-09 review.

## Technical context

**Language**: Python `>=3.11,<3.14`. **Deps**: existing only (`pydantic`, `sqlalchemy`, stdlib).
**Storage**: cases in `tests/evals/cases/*.jsonl` (committed); results in `<swarm home>/evals/results.jsonl` (workstation only, never committed).
**Testing**: `pytest` with a scripted fake chat model and a fixture SQLite queue DB; no live Ollama in CI.
**Constraints**: `CC <= 12`; the harness reads the queue DB with a read-only SQLite URI.

## Layout

| Piece | File |
| --- | --- |
| Case and result types, scorers (pure) | `alos/evals/scoring.py` |
| Planner and feeder 1 suites | `alos/evals/suites.py` |
| Queue and run-folder replay | `alos/evals/replay.py` |
| `alos eval run|replay|report` | `alos/evals/cli.py` |
| Planner prompt takes `today` | `alos/application/use_cases/plan_action.py` (one-argument change) |
| Golden cases | `tests/evals/cases/planner.jsonl`, `tests/evals/cases/feeder1.jsonl` |

Shared hot spots (`queue.py`, `burn.py`, `feeders.py`) are read, never edited. The optional burn-window job is a queue payload, not new queue code.

## Run (on the workstation)

```
alos eval run planner --model qwen3-coder:30b
alos eval run planner --model qwen2.5-coder:7b-instruct
alos eval replay queue --workflow issue_plan --days 30 --sample 20 --model qwen3-coder:30b
alos eval replay run-folder <run folder> --model gemma4:12b
alos eval report planner
```
