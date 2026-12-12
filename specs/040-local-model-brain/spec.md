# Feature Specification: Local Model Brain

**Feature Branch**: `040-local-model-brain`

**Created**: 2026-12-12

**Status**: Draft

**Implementation**: Partial (2026-12-12: embedder and feeder 1 on main; `alos ask` does not yet reach the model planner)

**Input**: "Make the brain call a local model: add an embeddings class and feeder 1 (index notes with related-note links), then route the dual-loop planner through the Ollama adapter instead of the keyword rule table with hardcoded drafts."

**Builds on**: [007](../007-dual-loop-reasoning/spec.md) (planner and evaluator loop), [017](../017-vector-store-and-rag-pipeline/spec.md) (FR-11-01, local embeddings), [029](../029-local-swarm-dispatcher/spec.md) (stage 3 feeder 1 and the vault bus), [036](../036-hexagonal-twelve-factor-refactor/spec.md) (ports and rings, ADR-0024).

## Why

The brain side of ALOS has no model in it. The dual-loop planner picks a draft from a keyword table whose drafts are hardcoded (a fixed meeting time, a fixed task title), the Ollama adapter is never called, and vault retrieval is BM25 only. Spec 029 stage 3 names feeder 1, the vault index with related notes by embedding similarity, as the first standing source of defined work, but it exists only as an unported prototype.

## Requirements

- **FR-4001**: An outbound `EmbedderPort` turns a list of texts into one vector per text. `OllamaEmbedder` implements it over Ollama `POST /api/embed`, in batches, with a deterministic offline mock for tests.
- **FR-4002**: Cosine similarity and top-k related ranking are pure domain functions; a note is never related to itself.
- **FR-4003**: Feeder 1 walks the vault's Markdown notes, skipping `Bus/` and hidden folders, and queues one `prose` job per note whose content hash differs from the hash stored when its index note was last written. Vectors are cached by content hash, so an unchanged note is never re-embedded.
- **FR-4004**: Related notes are computed by the feeder from embeddings, not by the worker model. The worker returns only a summary and tags, checked by the dispatcher's schema gate.
- **FR-4005**: The collector writes one index note per `ok` result under `Bus/Index/`, with the source hash, a line saying it is unreviewed local-model output, the summary, tags, and related notes as wiki links. It writes nowhere else in the vault, and records the hash only for notes it wrote.
- **FR-4006**: An outbound `ChatModelPort` sends chat messages with an optional JSON-schema `format`. `OllamaLLMAdapter` implements it.
- **FR-4007**: When a chat model is wired, `PlanActionUseCase` asks it for one action, constrained by the JSON schema of the action union, with the query, top vault context and any evaluator critique in the prompt, and validates the answer against the same union.
- **FR-4008**: When the model call fails or the answer does not validate, the planner falls back to the keyword registry for that draft and counts it (`planner.llm_fallback`), so the loop never stops on a model problem.
- **FR-4009**: The composition root wires the Ollama chat model into the planner only when `mock_mode` is off. Mock mode keeps the keyword registry, so existing tests and offline runs are unchanged.
- **FR-4010**: `alos/config/bootstrap.py` is the only place that builds the dual-loop use cases. `alos ask` (`ALOSStateGraph`) and the `PlannerNode` shim get them from there, so the planner behaves the same whatever entry point ran.

## Scenarios

```gherkin
Feature: Embeddings
  Scenario: Batch embed
    Given 70 texts and a batch size of 32
    When the embedder runs against Ollama
    Then it sends 3 requests to /api/embed and returns 70 vectors in input order

Feature: Feeder 1, vault index
  Scenario: Only changed notes are queued
    Given a note whose content hash equals the hash stored when its index note was written
    When the feeder builds the run
    Then no job is queued for that note

  Scenario: Nothing changed
    Given no note changed
    When the feeder builds the run
    Then no run folder is written

  Scenario: Related notes come from embeddings
    Given notes on gardening, compost and tax filing
    When the feeder builds the run
    Then the gardening note's related list ranks compost above tax filing
    And no note lists itself

  Scenario: Write boundary
    Given an ok result for a note
    When the collector runs
    Then it writes Bus/Index/<note path>.md only
    And the note says it is unreviewed local-model output
    And a failed or escalated job leaves the stored hash unchanged, so it is queued again

Feature: Planner on a local model
  Scenario: Model drafts the action
    Given a chat model that answers a valid Todoist task for "remind me to renew the passport"
    When the planner drafts
    Then the draft is that task, not the hardcoded "Schedule quarterly review"

  Scenario: Critique reaches the model
    Given an evaluator critique
    When the planner drafts again
    Then the critique text is in the prompt sent to the model

  Scenario: Model is down or answers junk
    Given the chat model raises or answers text that does not validate
    When the planner drafts
    Then the keyword registry's draft is returned and planner.llm_fallback is incremented

Feature: One composition root wires every entry point
  Scenario: alos ask uses the local model planner
    Given ALOS_MOCK_MODE is false
    And a ChatModelPort fake is registered in the composition root
    When the user runs "alos ask <query>"
    Then PlanActionUseCase receives that ChatModelPort
    And the fake records one chat call

  Scenario: Mock mode keeps the keyword fallback
    Given ALOS_MOCK_MODE is true
    When the user runs "alos ask <query>"
    Then PlanActionUseCase has no llm and uses the keyword registry

  Scenario: No use case is built outside the composition root
    When the test suite scans alos/ for "UseCase(" calls outside alos/config/bootstrap.py
    Then it finds only the allowed legacy list, and none in core/graph.py or core/planner.py
```

## Success criteria

- **SC-001**: With Ollama up and `ALOS_MOCK_MODE=false`, a dual-loop run produces a draft whose fields come from the query, on at least 8 of 10 hand-written queries. VERIFY on the workstation; the default planner model is `ALOS_OLLAMA_MODEL`.
- **SC-002**: One feeder 1 night over the real vault writes an index note for every changed note and none for unchanged ones.

## Kill criteria

Judged by the maintainer after two weeks of nights; nothing monitors these.

- If more than a third of planner drafts fall back to the keyword registry, the local planner model is not good enough: pick a larger model or drop FR-4007.
- If nobody opens a `Bus/Index/` note or follows a related link in two weeks, feeder 1 is producing unused work: stop scheduling it.

## Assumptions

- The embedding model defaults to `nomic-embed-text` (`ALOS_OLLAMA_EMBED_MODEL`). VERIFY it is pulled on the workstation.
- The `prose` class runs on `gemma4:12b` with 4 slots, as measured in spec 029 stage 3.
- The feeder 1 prototype in the swarm home was not readable from this session; this port follows the spec 029 contract, not the prototype's code.
