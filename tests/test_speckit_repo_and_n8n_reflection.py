"""RED-first unit and integration tests for SpecKitFilesystemRepository."""

from __future__ import annotations

from pathlib import Path

import pytest

from alos.adapters.outbound.speckit import SpecKitFilesystemRepository
from alos.application.ports.outbound import SpecKitRepositoryPort
from alos.domain.models.speckit import LifecycleState
from alos.domain.services.lifecycle_fsm import SpecKitLifecycleFSM


@pytest.mark.mocked
def test_speckit_filesystem_repository_roundtrip_and_corruption_fallback(tmp_path: Path) -> None:
    """Verify SpecKitFilesystemRepository load, save, slash normalization, and corrupt fallback."""
    repo = SpecKitFilesystemRepository(root_dir=tmp_path)
    assert isinstance(repo, SpecKitRepositoryPort)
    draft = repo.load_record("specs/036")
    assert draft.current_state == LifecycleState.DRAFT and draft.history[0]["state"] == "draft"
    approved = SpecKitLifecycleFSM.apply_transition(draft, "approved", reason="Reviewed")
    repo.save_record(approved)
    reloaded = repo.load_record("specs\\036")
    assert reloaded.current_state == LifecycleState.APPROVED
    assert len(reloaded.history) == 2
    bad_file = tmp_path / ".specify" / "lifecycle_records" / "corrupt.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    assert repo.load_record("corrupt").current_state == LifecycleState.DRAFT
