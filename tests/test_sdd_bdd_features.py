# TDD Tests mapping directly to SDD System Spec & BDD Gherkin Feature Specifications
# Feature spec traceability:
#   test_01  → specs/006-context-synthesis/spec.md
#   test_02  → specs/007-dual-loop-reasoning/spec.md
#   test_03  → specs/008-safety-matrix/spec.md
#   test_06  → specs/007-dual-loop-reasoning/spec.md (end-to-end)


def test_19_open_source_workflows_dir_configuration(monkeypatch, tmp_path):
    """BDD Scenario & Spec 19: Open-source configuration supports custom ALOS_WORKFLOWS_DIR
    Spec: specs/025-open-source-dual-repo-architecture/spec.md
    """
    from alos.core.config import ALOSConfig

    # Default workflows_dir fallback
    monkeypatch.delenv("ALOS_WORKFLOWS_DIR", raising=False)
    default_config = ALOSConfig()
    assert default_config.workflows_dir == "workflows"

    # Custom ALOS_WORKFLOWS_DIR via environment variable
    custom_dir = str(tmp_path / "custom_workflows")
    monkeypatch.setenv("ALOS_WORKFLOWS_DIR", custom_dir)
    custom_config = ALOSConfig()
    assert custom_config.workflows_dir == custom_dir


def test_22_backlog_hold_gate_and_artifact_burn(tmp_path):
    """Spec 037 (FR-3701..FR-3707): Hold latch gates active desk and burn writes deliverables."""
    from alos.runtime import QueueHoldLatch, RuntimePaths, bootstrap_home, review_jobs
    from alos.swarm.queue import main as queue_main

    home = tmp_path / "alos_home"
    boot = bootstrap_home(home=home)
    paths = RuntimePaths.resolve(home)
    QueueHoldLatch(paths.hold_file).engage_idle_gate(min_idle_s=300.0, reason="active coding")
    assert QueueHoldLatch(paths.hold_file).evaluate(user_idle_seconds=15.0).held is True

    enq_cmd = (
        f"--home {home} --mock enqueue --id sdd-burn-1 --repo brandon-fox/alos "
        "--workflow spec_audit --tier fast_coder --requires-merge --prompt Audit_Spec_037"
    ).split()
    assert queue_main(enq_cmd) == 0
    assert queue_main(["--home", str(home), "--mock", "resume"]) == 0
    assert queue_main(["--home", str(home), "--mock", "burn", "--max-jobs", "1"]) == 0
    assert (paths.results_dir / "brandon-fox__alos" / "sdd-burn-1.md").exists()
    assert (paths.results_dir / "burn_digest.md").exists()
    rev = review_jobs(db_url=boot["db_url"], repo_slug="brandon-fox/alos", action="approve")
    assert rev["updated"] == 1 and rev["target_state"] == "succeeded"
