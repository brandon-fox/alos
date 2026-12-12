# Flows

One diagram per loop, in the order a job travels: staged, leased, executed. Each step names the
function that does it. Diagrams show the main path and the exits that change what you see in the
queue; logging and tracing calls are left out.

## 1. Daemon tick

`alos-governor daemon` runs `_run_daemon` (`alos/swarm/queue.py`): take the PID lock, then call
`ComputeRuntimeLoop.run_once` every `poll_s` seconds until SIGTERM. On exit it evicts the model,
writes `health.json` as stopped and releases the lock.

```mermaid
flowchart TD
    start(["tick: _daemon_step"]) --> hold{"Hold latch held?<br/>QueueHoldLatch.evaluate<br/>manual, or user not idle"}
    hold -- yes --> rheld["outcome: held / held_user_active"]
    hold -- no --> work["has_runnable_work<br/>reclaim expired leases;<br/>queued or preempted rows exist"]
    work --> gov["HostGovernor.evaluate<br/>sample sensors, advance FSM"]
    gov --> can{"state can pull work?<br/>ARMED_IDLE, WARM_*, THROTTLED"}
    can -- no --> rgated["outcome: gated"]
    can -- yes --> lease["StickyEpochQueue.lease_next<br/>score = priority + age<br/>+ tier affinity + preempted bonus<br/>CAS update to leased"]
    lease -- "none" --> rstarved["outcome: starved or throttled_wait<br/>refresh keep-alive while lingering"]
    lease -- job --> tier["ModelSpinner.ensure_tier(job.model_tier)"]
    tier --> exec["executor(job, client, cancel_event)<br/>burn executor, see flow 4"]
    exec -- "PreemptedExecutionError" --> rel["release_preempted<br/>state = preempted, keep checkpoint"]
    exec -- "other exception" --> fail["fail_job"]
    exec -- result --> post{"re-evaluate governor:<br/>still allowed and not cancelled?"}
    post -- no --> rel
    post -- yes --> done["complete_job<br/>store result_json"]
    rheld & rgated & rstarved & rel & fail & done --> ledger["heartbeat health.json;<br/>ledger row hourly or on completed / preempted"]
    ledger --> wait(["wait poll_s, next tick"])
```

## 2. Governor states

`HostGovernor` (`alos/swarm/governor.py`). User activity and heat are checked first on every tick
and win over everything else. Recovery needs a dwell time so the state does not flap.

```mermaid
stateDiagram-v2
    [*] --> ARMED_IDLE
    ARMED_IDLE --> WARM_ACTIVE: work queued
    WARM_ACTIVE --> WARM_LINGER: queue empty
    WARM_LINGER --> WARM_ACTIVE: work queued
    WARM_LINGER --> ARMED_IDLE: linger expired / evict model
    ARMED_IDLE --> THROTTLED: warm temps or desktop input
    WARM_ACTIVE --> THROTTLED: warm temps or desktop input
    THROTTLED --> WARM_ACTIVE: recovered for throttle dwell, work queued
    THROTTLED --> ARMED_IDLE: recovered for throttle dwell, no work

    ARMED_IDLE --> USER_PREEMPTED: fullscreen game, blocked process, foreign VRAM, low commit
    WARM_ACTIVE --> USER_PREEMPTED
    WARM_LINGER --> USER_PREEMPTED
    THROTTLED --> USER_PREEMPTED
    ARMED_IDLE --> COOLING_CUTOFF: GPU, VRAM or CPU at cutoff temp
    WARM_ACTIVE --> COOLING_CUTOFF
    WARM_LINGER --> COOLING_CUTOFF
    THROTTLED --> COOLING_CUTOFF
    USER_PREEMPTED --> ARMED_IDLE: usage recovered and idle window met
    COOLING_CUTOFF --> ARMED_IDLE: below recovery floor for cooling dwell
```

Entering `USER_PREEMPTED` or `COOLING_CUTOFF` is a hard stop: the running job is cancelled
(it goes back to the queue as `preempted` with its checkpoint), sandbox containers are paused and
the model is evicted from VRAM (`HostGovernor._apply_transition_effects`).

While `THROTTLED` because of heat, the loop leases only jobs for the model already loaded, so it
never swaps models on a hot GPU. For other throttle causes (desktop input) it may lease another
tier after a five-second wait (`ComputeRuntimeLoop._resolve_tier_filter`).

## 3. Backlog staging (how work enters the queue)

`alos-governor backlog stage` (`alos/swarm/backlog.py`). `alos-governor enqueue` is the manual
path for one job or a JSON file.

```mermaid
flowchart LR
    gh["GitHub issues<br/>harvest_live_github_backlog<br/>gh issue list, noise filtered"] --> sel
    spk["SpecKit tasks.md<br/>harvest_local_spec_tasks"] --> sel
    bundled["Bundled backlog<br/>load_bundled_backlog"] --> sel
    sel["select_backlog_window<br/>tier and minutes per item"] --> stage["stage_backlog"]
    stage --> dedupe{"job_id already<br/>in queue?"}
    dedupe -- yes --> skip["skip"]
    dedupe -- no --> enq["StickyEpochQueue.enqueue<br/>state = queued"]
    enq --> latch["engage hold latch<br/>idle_gate (default) or manual"]
    latch --> man["write staged manifest"]
```

## 4. Burn executor (what a leased job does)

`build_burn_executor` (`alos/swarm/burn.py`) is the only executor the daemon uses. It routes on
`workflow_type`.

```mermaid
flowchart TD
    job(["LeasedJob"]) --> isbuild{"workflow_type == build<br/>and not mock?"}
    isbuild -- yes --> gate{"ALOS_BUILD_UNSANDBOXED=1<br/>and local_repo_path is a git repo?"}
    gate -- no --> err["raise: job fails"]
    gate -- yes --> rb["run_build, see flow 5"]
    isbuild -- no --> isburn{"burn workflow?<br/>spec_audit, issue_plan, task_patch,<br/>test_draft, review_fix, or write_artifact"}
    isburn -- no --> plain["default_prompt_executor<br/>one Ollama generate, traced"]
    isburn -- yes --> compose["_compose_burn_prompt<br/>workflow instructions + payload"]
    compose --> gen["generate, max 1800 tokens, 180 s"]
    gen --> files["_write_deliverable_files<br/>Markdown artifact + digest under results"]
    files --> wt["_maybe_stage_worktree<br/>if asked: copy artifact into an<br/>alos-burn worktree, uncommitted"]
    wt --> sb["_maybe_verify_in_sandbox<br/>test_draft only, if asked:<br/>run in Docker sandbox"]
    sb --> out(["result_json"])
    plain --> out
    rb --> out
```

## 5. Build executor (self-correcting code change)

`run_build` (`alos/swarm/build/executor.py`), spec 039. One item becomes up to N attempts, each in
a fresh git worktree; each attempt may draw several candidate diffs. Publishing a passing diff as
a PR is not on `main` yet.

```mermaid
flowchart TD
    item(["build item:<br/>title, acceptance, files"]) --> tri["triage.triage<br/>rules first, model breaks ties"]
    tri --> route{"label"}
    route -- underspecified --> refine["status: refine_spec<br/>no attempt runs"]
    route -- "mechanical / default:<br/>3 attempts x 1 candidate" --> plan
    route -- "multi_file: 5 x 3, plan first<br/>risky: 5 x 2, plan and test first" --> plan
    plan["optional _plan<br/>numbered plan, no code"] --> att["attempt n:<br/>add_worktree alos-build/slug-n"]
    att --> base{"n == 1?"}
    base -- yes --> red["run tests before change<br/>record baseline red or green"]
    base -- no --> prompt
    red --> prompt["build_prompt<br/>files, failing output, last feedback, plan"]
    prompt --> draw["_draw: ask model for a diff<br/>up to k candidates"]
    draw --> judge["_judge"]
    judge --> leak{"leak scan clean?"}
    leak -- no --> fb
    leak -- yes --> apply{"git apply ok?"}
    apply -- no --> fb
    apply -- yes --> tests{"tests pass?"}
    tests -- no --> fb
    tests -- yes --> ev{"baseline was red,<br/>or diff adds a test?"}
    ev -- no --> fb["feedback for next candidate / attempt"]
    ev -- yes --> pass(["status: passed<br/>keep worktree and diff"])
    fb --> more{"candidates or<br/>attempts left?"}
    more -- "candidate left" --> draw
    more -- "attempt left" --> att
    more -- no --> esc(["status: escalated<br/>last failure reason"])
```

## 6. Dispatcher (one run folder)

`execute` (`alos/swarm/dispatcher.py`), spec 029 stage 1. Standard library only. Jobs name a
class; the roster maps a class to a model and a number of slots.

```mermaid
flowchart TD
    run(["alos-dispatcher run-folder"]) --> gate{"--force, or gate():<br/>no listed process running and<br/>foreign VRAM under limit?"}
    gate -- busy --> busy(["summary: busy"])
    gate -- free --> tags["list installed models<br/>plan_phases: group jobs by model"]
    tags --> phase["for each model, in roster order:<br/>skip jobs already ok"]
    phase --> server["run_phase: start a dedicated<br/>ollama serve when slots > 1"]
    server --> fan["fan_out: thread pool of slots"]
    fan --> job["run_job: generate with output and<br/>time caps; validate against schema;<br/>retry with the rejection reason"]
    job --> res["write out/job-id.json:<br/>ok, timeout or escalate"]
    res --> abortset["more than 30% of first 10 jobs failed?<br/>stop starting new jobs"]
    abortset --> unload["unload model (keep_alive 0),<br/>stop dedicated server"]
    unload --> abort{"phase aborted?"}
    abort -- yes --> aborted(["summary: aborted"])
    abort -- no --> next{"more phases?"}
    next -- yes --> phase
    next -- no --> sum(["summary.json: done"])
```

## 7. Brain feeder (vault to index notes)

`alos/swarm/feeders.py`, spec 040. Three manual commands; nothing chains them yet.

```mermaid
sequenceDiagram
    actor O as Owner
    participant F as feeders brain build
    participant S as brain_state.json
    participant E as Ollama embed
    participant D as alos-dispatcher
    participant C as feeders brain collect
    participant V as Vault Bus/Index

    O->>F: build vault run-folder
    F->>S: read indexed hashes, cached vectors
    F->>E: embed notes whose hash is not cached
    F->>S: save vectors
    F->>F: changed = notes whose hash != indexed hash
    F->>F: top_related by cosine, k=5, min 0.3
    F-->>O: run folder, one prose job per changed note
    O->>D: alos-dispatcher run-folder
    D-->>O: out/job-id.json per note
    O->>C: collect vault run-folder
    C->>V: write index note for each ok result
    C->>S: record that note's hash
```

A note is queued again only when its content changes or its last job did not finish `ok`.

## 8. Planner (brain dual loop)

`DualLoopOrchestrator.run` (`alos/application/use_cases/dual_loop_orchestrator.py`), reached from
`alos ask` through `ALOSStateGraph.run` (`alos/core/graph.py`).

```mermaid
flowchart TD
    q(["alos ask query"]) --> ctx["AssembleContextUseCase<br/>vault profile, preferences,<br/>corrections, BM25 docs"]
    ctx --> draft["PlanActionUseCase.execute"]
    draft --> llm{"llm wired?"}
    llm -- "yes: BootstrapContainer only,<br/>mock mode off" --> chat["Ollama chat with JSON schema"]
    chat -- "valid action" --> evalr
    chat -- "error or invalid" --> kw
    llm -- "no: alos ask today" --> kw["keyword rule registry<br/>hardcoded drafts"]
    kw --> evalr["EvaluateActionUseCase<br/>risk LOW / MEDIUM / HIGH,<br/>preference and correction rules,<br/>decision log"]
    evalr --> valid{"valid?"}
    valid -- "no, attempts < 5" --> crit["feed critique back"] --> draft
    valid -- "no, 5 attempts" --> failed(["FAILED"])
    valid -- yes --> appr{"requires approval<br/>(HIGH risk)?"}
    appr -- "yes, gate absent or declines" --> pending(["PENDING_APPROVAL"])
    appr -- "no, or approved" --> mcp["MCPGateway.execute_tool<br/>mock unless configured"]
    mcp --> ok(["SUCCESS"])
```
