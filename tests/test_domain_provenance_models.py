"""Unit tests for PR-05 evaluation and speckit domain models.

Spec: specs/036-hexagonal-twelve-factor-refactor/spec.md (FR-3603, FR-3604)
Constitution: Article I (Pydantic v2 Validation), Article III (Provenance), Article IV (TDD)
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from alos.domain.models import speckit
from alos.domain.models.evaluation import EvaluationResult, RiskLevel


def _assert_rejected_attr(obj: Any, attr: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        setattr(obj, attr, value)


def _assert_invalid_payload(model_cls: type[BaseModel], payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        model_cls.model_validate(payload)


def test_evaluation_model_frozen() -> None:
    """Verify EvaluationResult immutability and schema."""
    r1 = EvaluationResult(valid=True, critique="VALID", risk_level=RiskLevel.HIGH)
    r2 = EvaluationResult(valid=False, critique="Violation")
    assert r1.preferences_checked is not r2.preferences_checked
    assert r1.corrections_checked is not r2.corrections_checked
    assert r2.risk_level is RiskLevel.LOW and r2.requires_approval is False
    _assert_rejected_attr(r1, "valid", False)
    _assert_invalid_payload(EvaluationResult, {"valid": True, "critique": "ok", "extra": 1})


def test_speckit_and_crew_models_frozen() -> None:
    """Verify speckit and crew models preserve fields and enforce immutability."""
    assert issubclass(speckit.InvalidStateTransitionError, ValueError)
    lifecycle = speckit.LifecycleRecord(feature_name="034-hexagonal")
    archive = speckit.ArchiveEntry(
        feature_name="034-hexagonal", original_path="specs/034", archive_path="specs/archive/034"
    )
    assert lifecycle.current_state is speckit.LifecycleState.DRAFT
    assert archive.state_at_archive is speckit.LifecycleState.ARCHIVED
    _assert_rejected_attr(lifecycle, "current_state", speckit.LifecycleState.APPROVED)
    _assert_rejected_attr(archive, "feature_name", "other")
