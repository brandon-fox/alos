# How ALOS runs today

> Written 2026-12-12 against `main` @ `ad9d684`. Every box in these diagrams names the file it
> lives in. Where the code and an older document disagree, the code wins and this page says so.

ALOS is two systems in one repository, and only one of them runs on its own:

| System | What it does | State | Entry point |
| --- | --- | --- | --- |
| **Swarm runtime** | Pulls jobs from a SQLite queue while the PC is idle and runs them on local Ollama models: prompts, structured deliverables, and self-correcting code builds. | Runs. A daemon on the workstation has completed 900+ jobs. | `alos-governor daemon` (`alos/swarm/queue.py`) |
| **Swarm dispatcher + feeders** | Runs a folder of independent jobs in model phases; feeders write those folders from the vault. | Runs by hand. No scheduler chains feeder, dispatcher and collect. | `alos-dispatcher <run>` (`alos/swarm/dispatcher.py`), `python -m alos.swarm.feeders` |
| **Brain (dual loop)** | Takes a question, assembles vault context, drafts an action, evaluates its risk, executes it through MCP. | Runs; MCP and n8n tool calls are mocks. Audit and decision logs go to JSONL, or to Postgres through working SQLAlchemy adapters when `use_postgres_logs` is set. | `alos ask "<query>"` (`alos/cli.py`) |

[`../architecture.md`](../architecture.md) describes the brain as designed. These pages describe
what the code does.

## Reading order

1. [C4 views](c4.md): who uses ALOS, which processes and stores exist, and the parts of the
   swarm runtime.
2. [Flows](flows.md): one diagram per loop: daemon tick, governor states, backlog staging,
   burn executor, build executor, dispatcher, brain feeder, planner.

## Findings while mapping

- `alos ask` never calls the local model. `alos/cli.py` builds `ALOSStateGraph`, and
  `alos/core/graph.py` constructs `PlanActionUseCase(tracer=tr)` with no `llm`, so the planner
  always falls back to the keyword registry. The model-backed planner from spec 040 is wired only
  in `BootstrapContainer.build` (`alos/config/bootstrap.py`), which only the `db` and `health`
  commands use.
- [`../swarm.md`](../swarm.md) says stage 2 (standing loop, ledger) is not built. It is: see the
  daemon flow.
- Two Ollama gates exist side by side: the governor's sensors and state machine
  (`alos/swarm/governor.py`, used by the daemon) and the dispatcher's one-shot `gate()`
  (`alos/swarm/dispatcher.py`, process list plus VRAM check).
