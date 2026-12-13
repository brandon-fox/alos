"""RED-first unit tests for Ring 1 pure domain policies, draft registry, and lifecycle FSM."""

from __future__ import annotations

import pytest

import alos.domain.services as svc
from alos.domain.models.speckit import InvalidStateTransitionError, LifecycleRecord, LifecycleState


def test_lifecycle_fsm() -> None:
    """SpecKitLifecycleFSM applies valid transitions and rejects jumps."""
    fsm = svc.SpecKitLifecycleFSM
    rec = LifecycleRecord(feature_name="036-test")
    nxt = fsm.apply_transition(rec, "in_progress", reason="Start")
    assert nxt.current_state == LifecycleState.IN_PROGRESS and len(nxt.history) == 1
    assert fsm.parse_state(LifecycleState.DRAFT) == LifecycleState.DRAFT
    for bad in (LifecycleState.ARCHIVED, "unknown_state"):
        with pytest.raises(InvalidStateTransitionError):
            fsm.apply_transition(rec, bad)
