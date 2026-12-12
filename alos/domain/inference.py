"""Result of one model or agent call made for a swarm job (spec 029, "Inference through ports").

Standard library only, and kept outside ``alos.domain.models`` (whose package imports
pydantic), so the stage 1 dispatcher still runs where the full ALOS environment is not
installed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


@dataclass(frozen=True)
class JobResult:
    """What a generate, embed or agent call returned, in ALOS terms rather than a vendor's.

    Counts are None when the runner did not report them. Durations are milliseconds.
    """

    text: str
    model: str
    done_reason: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    thinking: str = ""
    load_ms: float = 0.0
    prompt_ms: float = 0.0
    answer_ms: float = 0.0
    total_ms: float = 0.0
    embedding_dim: int = 0


class ModelCallKind(str, Enum):
    """Which model operation a ``ModelCall`` records."""

    GENERATE = "generate"
    CHAT = "chat"
    EMBED = "embed"


@dataclass(frozen=True)
class ModelCall:
    """One model call as a trace sink records it (spec 042 FR-4201).

    ``started_at`` is timezone-aware (UTC) and ``latency`` is wall time. ``messages`` holds
    (role, content) pairs for chat calls and ``schema`` the JSON schema sent, serialised.
    Text fields stay empty when not applicable.
    """

    kind: ModelCallKind
    model: str
    started_at: datetime
    latency: timedelta
    host: str = ""
    prompt: str = ""
    messages: tuple[tuple[str, str], ...] = ()
    schema: str | None = None
    answer: str = ""
    tokens_in: int | None = None
    tokens_out: int | None = None
    num_ctx: int | None = None
    num_predict: int | None = None
    done_reason: str | None = None
    error: str | None = None
    job_id: str | None = None
    workflow_type: str | None = None
    repo_slug: str | None = None
    prompt_version: str | None = None

    @property
    def truncated(self) -> bool:
        """True when the answer stopped at the token budget (FR-4208)."""
        return self.done_reason == "length"
