# Implementation Plan: Local Model Brain

**Branch**: `040-local-model-brain` | **Date**: 2026-12-12 | **Spec**: [spec.md](./spec.md)

## Summary

Three small pieces behind spec 036 ports: an embeddings adapter, feeder 1 on the stage 1 dispatcher, and a model-backed planner that falls back to the existing keyword registry.

## Technical Context

**Language/Version**: Python `>=3.11,<3.14`
**Primary Dependencies**: existing only: `pydantic` (action union schema and validation), stdlib HTTP.
**Storage**: feeder state in `<swarm home>/feeders/brain_state.json` (hash and vector per note); index notes in `<vault>/Bus/Index/`.
**Testing**: `pytest` with the mock embedder and a scripted chat model; no live Ollama in CI.
**Constraints**: `CC <= 12`; Ring 1 and 2 import only domain, application and `pydantic`.

## Layout

| Piece | Ring | File |
| --- | --- | --- |
| `EmbedderPort`, `ChatModelPort` | 2 | `alos/application/ports/outbound.py` |
| `cosine`, `top_related` | 1 | `alos/domain/services/similarity.py` |
| `OllamaEmbedder` | 3 | `alos/adapters/outbound/llm/ollama_embedder.py` |
| `OllamaLLMAdapter.chat(format=)` | 3 | `alos/adapters/outbound/llm/ollama_adapter.py` |
| Model-backed drafts with fallback | 2 | `alos/application/use_cases/plan_action.py` |
| Wiring | 4 | `alos/config/bootstrap.py` |
| Feeder 1 build and collect, CLI | swarm | `alos/swarm/feeders.py` |

## Run

```
python -m alos.swarm.feeders brain build <vault> <run folder>
python -m alos.swarm.dispatcher <run folder>
python -m alos.swarm.feeders brain collect <vault> <run folder>
```
