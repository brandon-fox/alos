# Traceability

> Generated 2026-12-13 by `scripts/traceability.py` from `specs/`, `tests/features/` and `docs/adr/`. Regenerate rather than edit. A feature with no acceptance file is a gap, listed as `none`; 24 of 43 specs have no matched feature file today.

A feature file that opens with a comment of the form `# spec: NNN-slug` is matched to that spec outright. Otherwise matching is by shared slug words (two words, or one word of seven or more letters); a row marked `none` may have coverage under a different name. The honest reading is the gap count, not the match count.

**Implementation** is read from a `**Implementation**: built | partial | scaffold` line in each spec.md: built runs for real, partial runs with parts missing, scaffold has code and tests but nothing real behind it. `unset` means nobody has checked. **Tasks** counts checked boxes in tasks.md; a spec can tick every task and still be a scaffold, so read the two together. Today: 2 built, 3 partial, 2 scaffold, 36 unset.

| Spec | Implementation | spec.md | plan.md | Tasks | Acceptance feature | ADR |
| --- | --- | --- | --- | --- | --- | --- |
| [001-fix-ci-pyadr](../specs/001-fix-ci-pyadr/) | unset | yes | yes | 3/3 | none | none |
| [002-crewai-local-orchestration](../specs/002-crewai-local-orchestration/) | unset | yes | yes | 7/7 | none | none |
| [003-rust-core-architectural-refactor](../specs/003-rust-core-architectural-refactor/) | unset | yes | yes | 19/19 | none | [0013-adopt-rust-native-core-engine-and-p](adr/0013-adopt-rust-native-core-engine-and-pre-refactor-test-fortification-architecture.md) |
| [004-rust-native-perf](../specs/004-rust-native-perf/) | unset | yes | yes | 7/7 | none | [0012-use-pyo3-and-maturin-for-rust-nativ](adr/0012-use-pyo3-and-maturin-for-rust-native-performance-extensions.md) |
| [005-fix-all-github-issues](../specs/005-fix-all-github-issues/) | unset | yes | yes | 6/6 | none | none |
| [006-context-synthesis](../specs/006-context-synthesis/) | unset | yes | yes | 17/17 | [01_context_synthesis.feature](../tests/features/01_context_synthesis.feature) | none |
| [007-dual-loop-reasoning](../specs/007-dual-loop-reasoning/) | unset | yes | yes | 16/16 | none | [0004-implement-dual-loop-reasoning-core-](adr/0004-implement-dual-loop-reasoning-core-with-safety-matrix-gate.md) |
| [008-safety-matrix](../specs/008-safety-matrix/) | unset | yes | yes | 8/8 | none | [0004-implement-dual-loop-reasoning-core-](adr/0004-implement-dual-loop-reasoning-core-with-safety-matrix-gate.md) |
| [009-mcp-integrations](../specs/009-mcp-integrations/) | scaffold | yes | yes | 9/9 | [04_mcp_integrations.feature](../tests/features/04_mcp_integrations.feature) | none |
| [010-audit-and-decision-log](../specs/010-audit-and-decision-log/) | unset | yes | yes | 13/13 | [05_audit_logging.feature](../tests/features/05_audit_logging.feature) | none |
| [011-rag-and-knowledge-base](../specs/011-rag-and-knowledge-base/) | unset | yes | yes | 5/5 | [06_rag_knowledge_base.feature](../tests/features/06_rag_knowledge_base.feature) | none |
| [012-postgres-orm-migrations](../specs/012-postgres-orm-migrations/) | unset | yes | yes | 6/6 | [07_postgres_orm_migrations.feature](../tests/features/07_postgres_orm_migrations.feature) | [0007-adopt-sqlalchemy-orm-and-alembic-fo](adr/0007-adopt-sqlalchemy-orm-and-alembic-for-postgresql-data-models-and-migrations.md) |
| [013-obsidian-vault-brain-integration](../specs/013-obsidian-vault-brain-integration/) | unset | yes | yes | 8/8 | [08_obsidian_vault_brain.feature](../tests/features/08_obsidian_vault_brain.feature) | [0003-adopt-local-obsidian-vault-and-vect](adr/0003-adopt-local-obsidian-vault-and-vector-store-for-memory-rag.md) |
| [014-langgraph-n8n-self-reflection](../specs/014-langgraph-n8n-self-reflection/) | scaffold | yes | yes | 7/7 | [langgraph_n8n_loop.feature](../tests/features/langgraph_n8n_loop.feature) | [0010-adopt-langgraph-for-autonomous-self](adr/0010-adopt-langgraph-for-autonomous-self-reflection-loops-over-n8n-workflows.md) |
| [015-core-frameworks-and-runtime](../specs/015-core-frameworks-and-runtime/) | unset | yes | yes | 4/4 | [runtime_observability_monitoring.feature](../tests/features/runtime_observability_monitoring.feature) | none |
| [016-database-and-orm-evolution](../specs/016-database-and-orm-evolution/) | unset | yes | yes | 4/4 | none | none |
| [017-vector-store-and-rag-pipeline](../specs/017-vector-store-and-rag-pipeline/) | unset | yes | yes | 4/4 | none | [0003-adopt-local-obsidian-vault-and-vect](adr/0003-adopt-local-obsidian-vault-and-vector-store-for-memory-rag.md) |
| [018-agent-orchestration-and-state-graphs](../specs/018-agent-orchestration-and-state-graphs/) | unset | yes | yes | 4/4 | none | none |
| [019-mcp-gateways-and-protocols](../specs/019-mcp-gateways-and-protocols/) | unset | yes | yes | 4/4 | none | none |
| [020-observability-metrics-and-tracing](../specs/020-observability-metrics-and-tracing/) | unset | yes | yes | 4/4 | [observability_and_tracing.feature](../tests/features/observability_and_tracing.feature) | [0014-adopt-local-first-runtime-observabi](adr/0014-adopt-local-first-runtime-observability-metrics-tracing-and-monitoring.md) |
| [021-testing-bdd-and-qa-automation](../specs/021-testing-bdd-and-qa-automation/) | unset | yes | yes | 4/4 | none | none |
| [022-quality-gates-linting-and-security](../specs/022-quality-gates-linting-and-security/) | unset | yes | yes | 4/4 | none | none |
| [023-build-tooling-and-monorepo-workflow](../specs/023-build-tooling-and-monorepo-workflow/) | unset | yes | yes | 4/4 | none | none |
| [024-architectural-patterns-and-cqrs](../specs/024-architectural-patterns-and-cqrs/) | unset | yes | yes | 4/4 | none | none |
| [025-open-source-dual-repo-architecture](../specs/025-open-source-dual-repo-architecture/) | unset | yes | yes | 4/4 | none | [0009-adopt-open-source-dependencies-for-](adr/0009-adopt-open-source-dependencies-for-alos-core-architecture.md) |
| [026-github-actions-expansion](../specs/026-github-actions-expansion/) | unset | yes | yes | 10/10 | none | none |
| [027-speckit-lifecycle-archiving](../specs/027-speckit-lifecycle-archiving/) | unset | yes | yes | 14/14 | [speckit_lifecycle_archiving.feature](../tests/features/speckit_lifecycle_archiving.feature) | none |
| [028-enforce-fixed-action-hashes](../specs/028-enforce-fixed-action-hashes/) | unset | yes | yes | 5/5 | [enforce_fixed_action_hashes.feature](../tests/features/enforce_fixed_action_hashes.feature) | none |
| [029-local-swarm-dispatcher](../specs/029-local-swarm-dispatcher/) | partial | yes | yes | 11/21 | none | none |
| [030-swarm-test-sandbox](../specs/030-swarm-test-sandbox/) | unset | yes | yes | 5/8 | none | none |
| [031-runtime-observability-monitoring](../specs/031-runtime-observability-monitoring/) | unset | yes | yes | 6/6 | [runtime_observability_monitoring.feature](../tests/features/runtime_observability_monitoring.feature) | [0014-adopt-local-first-runtime-observabi](adr/0014-adopt-local-first-runtime-observability-metrics-tracing-and-monitoring.md) |
| [032-preemptible-compute-governor](../specs/032-preemptible-compute-governor/) | built | yes | yes | 8/8 | [preemptible_compute_governor.feature](../tests/features/preemptible_compute_governor.feature) | [0015-adopt-preemptible-host-governor-and](adr/0015-adopt-preemptible-host-governor-and-sticky-model-epoch-queue.md) |
| [033-automatic-signed-pr-rebase](../specs/033-automatic-signed-pr-rebase/) | unset | yes | yes | 5/5 | [automatic_signed_pr_rebase.feature](../tests/features/automatic_signed_pr_rebase.feature) | [0017-adopt-signed-ci-pr-rebase-and-unive](adr/0017-adopt-signed-ci-pr-rebase-and-universal-auto-merge.md) |
| [034-portable-production-runtime](../specs/034-portable-production-runtime/) | unset | yes | yes | 7/7 | [portable_runtime.feature](../features/portable_runtime.feature) | [0018-adopt-dual-mode-portable-wheel-and-](adr/0018-adopt-dual-mode-portable-wheel-and-hardened-container-production-runtime.md) |
| [035-parallel-testing-and-qa-matrix](../specs/035-parallel-testing-and-qa-matrix/) | unset | yes | yes | 7/8 | [concurrency_and_parity.feature](../features/concurrency_and_parity.feature) | [0020-adopt-property-fuzzing-differential](adr/0020-adopt-property-fuzzing-differential-native-verification-mutation-testing-and-dual-os-coverage-matrix.md) |
| [036-hexagonal-twelve-factor-refactor](../specs/036-hexagonal-twelve-factor-refactor/) | unset | yes | yes | 6/28 | [10_twelve_factor_config.feature](../tests/features/10_twelve_factor_config.feature) | [0013-adopt-rust-native-core-engine-and-p](adr/0013-adopt-rust-native-core-engine-and-pre-refactor-test-fortification-architecture.md) |
| [037-backlog-staging-and-burn](../specs/037-backlog-staging-and-burn/) | built | yes | yes | 11/11 | [backlog_hold_and_burn.feature](../tests/features/backlog_hold_and_burn.feature) | [0025-adopt-multi-repo-backlog-harvester-](adr/0025-adopt-multi-repo-backlog-harvester-active-use-hold-latch-and-artifact-burn-executor.md) |
| [038-enterprise-cicd-pipeline](../specs/038-enterprise-cicd-pipeline/) | unset | yes | yes | 9/18 | none | none |
| [039-self-correcting-build-executor](../specs/039-self-correcting-build-executor/) | partial | yes | yes | 10/30 | none | none |
| [040-local-model-brain](../specs/040-local-model-brain/) | partial | yes | yes | 5/7 | none | [0016-evaluate-local-model-gateway-routin](adr/0016-evaluate-local-model-gateway-routing-shim-vs-litellm-proxy.md) |
| [041-prompt-eval-replay](../specs/041-prompt-eval-replay/) | unset | yes | yes | 1/9 | none | none |
| [042-model-call-tracing](../specs/042-model-call-tracing/) | unset | yes | yes | 3/10 | [observability_and_tracing.feature](../tests/features/observability_and_tracing.feature) | none |
| [043-trim-to-core](../specs/043-trim-to-core/) | unset | yes | yes | 2/10 | none | none |
