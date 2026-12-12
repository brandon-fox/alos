"""Pure domain model for a chat model's answer, independent of any vendor payload.

Ring 1 (Pure Domain): stdlib + pydantic only (Constitution Articles I §1, V).
Spec: specs/036-hexagonal-twelve-factor-refactor/spec.md (FR-3619).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ChatReply(BaseModel):
    """Immutable answer from a ChatModelPort: the assistant text and the model that wrote it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    content: str
    model: str
