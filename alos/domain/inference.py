"""Result of one model or agent call made for a swarm job (spec 029, "Inference through ports").

Standard library only, and kept outside ``alos.domain.models`` (whose package imports
pydantic), so the stage 1 dispatcher still runs where the full ALOS environment is not
installed.
"""

from __future__ import annotations

from dataclasses import dataclass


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
