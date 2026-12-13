# Converge on OpenClaw as agent layer and trim ALOS to the idle-gated queue

* Status: accepted
* Deciders: Brandon Fox
* Date: 2026-12-13

Technical Story: `specs/043-trim-to-core/spec.md`

## Context and Problem Statement

ALOS grew agent, planner, workflow, Rust, Postgres and enterprise CI layers that have no live caller on the workstation. Only the swarm queue, the preemptible governor, the ledger, burn and the feeders run. OpenClaw already provides an agent runtime with a scheduler, a Docker sandbox, tool allow/deny lists and an Ollama provider (docs.openclaw.ai, read 2026-12-13).

Which parts of ALOS are worth keeping when OpenClaw is the agent layer?

## Decision Drivers

* Run what exists instead of building more machinery
* One agent layer, adopted rather than written
* Keep the one thing nothing else does: do not use the GPU while the maintainer is using the machine, and find work when it is idle

## Considered Options

* Option 1: Keep only the idle-gated queue, governor, ledger, burn and feeders; OpenClaw does agent work through `AgentRunnerPort`
* Option 2: Keep ALOS as is and add an OpenClaw runner beside the existing agent layers
* Option 3: Archive ALOS now and run everything from OpenClaw automations

## Decision Outcome

Chosen option: "Option 1", because it removes code with no live caller, keeps the preemption ALOS uniquely provides, and leaves Option 3 as a measured follow-up (kill criterion K4 in spec 043) instead of a guess.

### Positive Consequences

* Roughly 60% less Python to keep green; Rust, Postgres and most CI workflows go
* A single seam (`AgentRunnerPort`) for the agent layer

### Negative Consequences

* `alos ask`, the dual-loop planner, CrewAI crews and the n8n client stop existing
* An OpenClaw runner is built only if the one-evening trial passes; until then queued jobs run on Ollama directly as today

## Pros and Cons of the Options

### Option 1

* Good, because every kept module has a running caller
* Good, because each deletion layer can be reverted alone
* Bad, because OpenClaw is not yet trialled on the workstation

### Option 2

* Good, because nothing is removed
* Bad, because it adds a fourth agent layer to three unused ones

### Option 3

* Good, because it removes all ALOS code
* Bad, because OpenClaw's scheduler has no known way to yield the GPU when a game starts; unverified

## Links

* Supersedes the agent-layer parts of specs 002, 007, 014, 018 and 039
