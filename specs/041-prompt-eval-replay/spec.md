# Feature Specification: Prompt Eval and Replay

**Feature Branch**: `041-prompt-eval-replay`

**Created**: 2026-12-12

**Status**: Draft (spec only, nothing built)

**Input**: "ALOS is missing an evaluation harness for agent prompts and replay of past prompts to measure success. Don't build this, spec it, and propose existing solutions only if valuable."

**Builds on**: [040](../040-local-model-brain/spec.md) (SC-001, SC-002 and its kill criteria), [029](../029-local-swarm-dispatcher/spec.md) (run folders), [032](../032-preemptible-compute-governor/spec.md) and [037](../037-backlog-staging-and-burn/spec.md) (the queue whose jobs are replayed).

**Scope note**: this spec serves spec 040's success and kill criteria and adds no new runtime area. It measures prompts that already run; it does not add agents, prompts or models.

## Why

Spec 040's success and kill criteria are numbers (8 of 10 query-derived drafts; fallback at most one third), but the only way to get them today is a throwaway script. On 2026-12-11 that script (`e2_e3.py` in the workstation evals folder) measured, on `qwen3-coder:30b`:

| Measure | Result | Bar |
| --- | --- | --- |
| Planner drafts with fields from the query | 7/10 | 8/10 (SC-001) |
| Action type right | 3/10 | none set |
| Fallback rate | 0.20 | at most 1/3 (040 kill line) |
| Median latency | 3.4 s | none set |
| Feeder 1 notes indexed | 94/95 | every changed note (SC-002) |

The script cannot be rerun against another model or a later commit and compared, because nothing stores its results. It also counted a fallback draft's action type as a hit when the keyword registry happened to guess right, and it could not tell a context overflow (the 21k-character `Burn/Ledger.md` against `num_ctx` 8192) from a model failure.

What exists to replay, checked 2026-12-12:

- The queue DB (`compute_work_queue`) holds about 910 succeeded jobs, each with the full prompt in `payload` and the answer, model and a token trace (`prompt_tokens`, `num_ctx`, `fits_context`, `done_reason`) in `result_json`. Most are `spec_audit` (625) and `issue_plan` (240). This is the replay corpus.
- Dispatcher run folders keep the prompt, schema, a copy of each input and each output (`out/<job>.json`), so feeder 1 runs replay as they are.
- Planner calls are not recorded anywhere. They run in-process from `alos ask`, not through the queue, and telemetry spans hold timings only. Real planner traffic is manual and rare, so this spec covers the planner with golden cases, not with replay.
- `ledger.jsonl` (one line per dispatcher run) and `compute_capacity_ledger` (thermal and capacity rows) hold no prompts. They are not a replay source.

A queue `succeeded` only means the worker returned. In the same snapshot, 16 of the 21 `build` jobs marked `succeeded` had `result_json.status` of `escalated` (five attempts, no diff), and 55 succeeded answers were cut off (`done_reason` is `length`). Payloads carry an `expects` list of required headings, but no code in the repo checks it (VERIFY: a swarm-home script may). On 2026-12-12 a dogfood batch had 97 of 137 jobs succeed in about 10 minutes, and 16 reviews said "nothing found". Neither number says whether any work was done. So the harness needs its own per-job verdict, and a silent pass or a job that did nothing counts as a failure.

## Requirements

- **FR-4101**: Golden cases live in version-controlled JSONL files, one per suite: `planner` (query, expected `action_type`, required substrings, a fixed "today" date) and `feeder1` (a note snapshot, its expected tags or none, and its size). The planner suite starts from the ten queries of 2026-12-11.
- **FR-4102**: Scoring is a pure function per suite. For the planner, each case records `type_ok`, `fields_ok`, `fallback`, a fallback reason (`transport`, `union_tag_not_found`, `validation`, `timeout`), latency and error. A fallback draft never counts as `type_ok` or `fields_ok`. Aggregates: query-derived drafts (not fallback and `fields_ok`, the SC-001 measure), type accuracy, fallback rate, median latency.
- **FR-4103**: The planner prompt takes "today" as an argument instead of reading the clock, so the same case renders the same prompt on any day.
- **FR-4104**: Every result carries a prompt version: a short hash of the system prompt, the user-message template and the JSON schema (planner) or of the prompt file plus schema (dispatcher jobs). A change of prompt is never mistaken for a change of model.
- **FR-4105**: Replay reads jobs from the queue DB, read-only, filtered by `workflow_type`, date range and a sample size, sends each recorded prompt to a named model with the recorded `num_ctx`, and scores both the recorded answer and the new one with the same mechanical checks: finished (`done_reason` is `stop`), fits context, latency, tokens per second, and a per-workflow shape check (for example, an `issue_plan` answer has a "Tests first" section). It never writes to the queue.
- **FR-4106**: Feeder 1 replay reruns a kept run folder's jobs on a named model and scores schema-valid rate and ok rate. Before any model call it estimates each input's tokens against `num_ctx` and reports oversize inputs as `context_overflow`, a category of its own that is not counted as a model failure.
- **FR-4107**: Each eval or replay run appends one line to `<swarm home>/evals/results.jsonl`: run id, suite, model, prompt version, git commit, case count and the aggregates. `alos eval report` prints the last runs per suite and model as a table. That table is the only "over time and across models" view; there is no dashboard.
- **FR-4108**: Live runs happen only on the workstation, by hand or as one low-priority queue job in the burn window. CI runs the scorers and the replay loop against a scripted fake model only.
- **FR-4109**: The planner suite exits non-zero when query-derived drafts fall below 8 of 10 or the fallback rate passes one third, so a run states pass or fail against spec 040 without reading numbers.
- **FR-4110**: Recorded prompts and answers stay on the workstation. Results lines hold metrics and job ids, not prompt text, so a results file can be shared without leaking vault or repo content.

- **FR-4111**: Every replayed or live job gets a verdict of its own, separate from the queue state: `verified` (the evidence check for its type passed), `failed` (a check failed), or `unverified` (no check exists for its type). Success rate is `verified` divided by all jobs. `failed` and `unverified` both count against it, and the queue's `succeeded` is never counted.
- **FR-4112**: These count as `failed` for every job type: no answer, an empty answer, an answer cut off (`done_reason` is `length`), a missing heading from the payload's `expects` list, an inner status that is not a pass (such as a `build` result of `escalated`), and a result with no artifact where the job type promises one.
- **FR-4113**: A "nothing found" or "none" answer passes only if it shows what was checked: at least one citation of a real file and line, at the job's `head` commit, whose line contains the cited symbol. A "nothing found" with no checkable citation is `failed`, not a clean result.
- **FR-4114**: Citations are checked mechanically. Each cited `path:line` must exist at the job's `head` commit, and the cited symbol or quoted text must appear on that line or within two lines of it. A job whose citations mostly fail (more than one in five) is `failed`. Payloads from the backlog feeder record `head`; other producers (`build`, ad hoc prompts) do not. For a job without `head`, citations are checked at the last `main` commit before the job's `created_at`, and the result line marks the commit as inferred. New producers must record `head`.
- **FR-4115**: Each job type has one evidence check, kept as a small table in code:

| Job type | Verified when |
| --- | --- |
| `spec_audit` | The answer has at least one requirement row, or an explicit empty result with a cited `path:line` per FR-4113; every `built` or `partial` row cites a `path:line` that passes FR-4114; every `## Next build items` block parses as JSON with the fields the prompt names |
| `issue_plan` | Test names under `## Tests first` are valid Python identifiers in a file the prompt listed; `## Acceptance` holds one Given, When and Then |
| `task_patch` | The diff applies cleanly at `head` (`git apply --check`); the `## Tests` section parses as Python |
| `build` | The inner status is `passed`, and the stored diff applies cleanly and changes at least one file outside `tests/` (the build prompt asks for a diff only, so there is no separate tests section) |
| Review jobs (`review_fix` and any `*review*`) | At least one finding or one "checked" line cites a real symbol per FR-4113 and FR-4114 |
| `test_draft` | The Python block parses (`ast.parse`, which runs nothing) and defines at least one `test_` function; on the workstation, `pytest --collect-only` finds it, run only inside the spec 030 sandbox with a 60-second timeout, because collection imports the code |
| `bugfix` | The Python block parses and defines the function named in the prompt |
| `security_audit` | Every rule id named in the prompt appears in the answer next to a cited line of the given code |
| Any other type | `unverified` until a check is added |

- **FR-4116**: The report shows, per job type, counts of `verified`, `failed` (with the first failed check named) and `unverified`, next to the queue's own `succeeded` count, so the gap between "returned" and "did the work" is visible.

## Scenarios

```gherkin
Feature: Planner golden suite
  Scenario: Reproduce the 2026-12-11 numbers
    Given the ten planner cases and qwen3-coder:30b
    When the planner suite runs on the workstation
    Then it reports query-derived drafts, type accuracy, fallback rate and median latency
    And the numbers are within one case of 7/10, 3/10 and 0.20

  Scenario: A fallback is never a hit
    Given the model answers JSON without action_type
    And the keyword registry happens to pick the expected action type
    When the case is scored
    Then type_ok and fields_ok are false
    And the fallback reason is union_tag_not_found

  Scenario: Same prompt on any day
    Given a case with today fixed to 2026-12-11
    When it renders on 2026-12-20
    Then the prompt sent to the model is byte-identical to the one rendered on 2026-12-11

  Scenario: Below the bar fails the run
    Given 7 of 10 drafts are query-derived
    When the suite finishes
    Then it exits non-zero and names SC-001

Feature: Compare models
  Scenario: Two models, one table
    Given planner results for qwen3-coder:30b and qwen2.5-coder:7b-instruct with the same prompt version
    When the maintainer runs "alos eval report planner"
    Then one row per model shows the aggregates, prompt version and commit

  Scenario: Prompt change is visible
    Given the system prompt changed between two runs on the same model
    When the report prints
    Then the two rows show different prompt versions

Feature: Replay past queue jobs
  Scenario: Replay a sample on a new model
    Given 20 succeeded issue_plan jobs from the last 30 days
    When replay runs them on a candidate model
    Then each job is scored for finished, fits context, latency and shape, for both the recorded and the new answer
    And the queue DB is unchanged

  Scenario: Truncated answer
    Given a replayed answer with done_reason "length"
    When it is scored
    Then it fails the finished check

Feature: Feeder 1 replay
  Scenario: Oversize note is reported, not blamed on the model
    Given a run folder input of about 21,000 characters and num_ctx 8192
    When feeder 1 replay starts
    Then that job is reported as context_overflow before any model call
    And the remaining jobs run and are scored
Feature: A silent pass is a failure
  Scenario: Build that escalated is not a success
    Given a build job in state succeeded whose result status is escalated
    When the job is scored
    Then its verdict is failed with the check "inner status not passed"

  Scenario: Review that found nothing and checked nothing
    Given a review answer that says "nothing found" and cites no file or line
    When the job is scored
    Then its verdict is failed with the check "no evidence of what was checked"

  Scenario: Review that found nothing after real checks
    Given a review answer that says "nothing found"
    And it cites alos/swarm/queue.py:475 with record_ledger_entry, which is on that line at the job's head commit
    When the job is scored
    Then its verdict is verified

  Scenario: Invented citation
    Given a spec_audit row marked built that cites alos/swarm/burn.py:9000
    And burn.py has fewer lines than that at the job's head commit
    When the job is scored
    Then the citation fails and the row does not count as evidence

  Scenario: Truncated answer
    Given an answer with done_reason length
    When the job is scored
    Then its verdict is failed, whatever its text says

  Scenario: Test draft that does not parse
    Given a test_draft answer whose Python block has a syntax error
    When the job is scored
    Then its verdict is failed with the check "does not parse"

  Scenario: Audit with no content
    Given a spec_audit answer that says "Audit complete" and has no requirement rows
    When the job is scored
    Then its verdict is failed with the check "no audit rows"

  Scenario: Job without a recorded head commit
    Given a review job whose payload has no head
    When its citations are checked
    Then they are checked at the last main commit before the job was created
    And the result marks the commit as inferred

  Scenario: Unknown job type
    Given a job type with no evidence check
    When the job is scored
    Then its verdict is unverified and it counts against the success rate

  Scenario: Fast batch is reported honestly
    Given 137 jobs of which the queue marks 97 succeeded
    When the report prints
    Then it shows the queue's 97 next to the verified count per job type
```

## Success criteria

- **SC-4101**: The planner suite reproduces the 2026-12-11 numbers on `qwen3-coder:30b` within one case each. VERIFY on the workstation.
- **SC-4102**: One command compares two models on the planner suite, and the run finishes in under 10 minutes on the workstation. VERIFY.
- **SC-4103**: Replay of 20 `issue_plan` jobs gives a shape verdict that agrees with the maintainer's own read on at least 8 of 10 sampled answers.
- **SC-4104**: Scoring the 2026-12-12 dogfood batch gives a verified count per job type, and the maintainer agrees with the verdict on at least 9 of 10 sampled jobs, including at least 3 of the "nothing found" reviews.

## Kill criteria

Judged by the maintainer on 2027-01-09, with the viability review; nothing monitors these.

- If the harness has run fewer than 3 times on the workstation by then, it is unused: delete the code and keep only the golden case files.
- If no run changed a decision (planner model choice, a prompt edit, or the spec 040 kill call), stop adding to it.
- If replay's shape check disagrees with the maintainer on more than 2 of 10 sampled answers (SC-4103), drop replay scoring and keep only the golden suites.
- If the verified rate on real batches stays under one half for two weeks, the swarm is mostly producing unused output: stop queuing the job types with the lowest verified rate before adding any more.
- If the harness code passes about 400 lines, stop growing it and move the suites to pydantic-evals (see plan.md) instead.

## Out of scope

- LLM-as-judge scoring, dashboards, hosted eval services, and CI runs against a live model.
- Recording live planner calls. Revisit only if `alos ask` traffic becomes regular.
- Fixing what the evals found. The planner schema not requiring `action_type`, the ignored `ALOS_OLLAMA_*` settings and the feeder `num_ctx` overflow are spec 040 bugs, tracked there.
- Prompts outside spec 040 and the queue (n8n, crews, MCP).

## Assumptions

- The queue DB stays at `~/.alos/queue/compute_queue.db` (SQLite) and keeps succeeded jobs. VERIFY retention: nothing is known to prune it.
- Dispatcher run folders for feeder 1 are kept after collect. VERIFY where the 2026-12-11 run folder is.
- `num_ctx` is 8192 for every dispatcher class today.
