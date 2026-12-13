"""Hexagonal Ring 2 inbound (driving) CQRS handler protocols."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from alos.domain.models.context import ContextPayload as _Ctx


@runtime_checkable
class AssembleContextHandler(Protocol):
    """Inbound query port assembling immutable ContextPayload from vault and memory."""

    def execute(self, user_query: str, *, top_k: int = 5) -> _Ctx:
        """Assemble context for user_query."""
