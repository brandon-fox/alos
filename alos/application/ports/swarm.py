"""Driven ports the swarm calls to run jobs (spec 029, "Inference through ports").

The swarm owns scheduling, preemption, budgets and the ledger. Model calls, model lifecycle
and agent runs go through these ports, so a new runner is registered in the composition root
without editing ``alos/swarm``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from alos.domain.inference import JobResult

_Map = dict[str, Any]


@runtime_checkable
class InferencePort(Protocol):
    """Generation and embedding on the model host the governor has warmed."""

    def generate(
        self,
        model: str,
        prompt: str,
        *,
        options: _Map,
        timeout: float,
        keep_alive: str = "10m",
        schema: _Map | None = None,
        think: bool | None = None,
    ) -> JobResult:
        """One non-streamed completion, constrained to ``schema`` when given."""

    def embed(self, model: str, text: str, *, timeout: float, keep_alive: str = "10m") -> JobResult:
        """Embed one text; the result carries the vector size."""


@runtime_checkable
class ModelHostPort(Protocol):
    """Model lifecycle on one host: what is loaded, warm a model, drop a model."""

    def loaded(self, timeout: float = 10.0) -> list[_Map]:
        """Models in memory: ``name``, ``size_vram`` and ``context_length`` per entry."""

    def warm(
        self, model: str, *, embedding: bool, keep_alive: str, num_ctx: int, timeout: float = 60.0
    ) -> str | None:
        """Load ``model``; return recoverable failure detail, or None once it is warm."""

    def unload(self, model: str, *, embedding: bool = False, timeout: float = 10.0) -> None:
        """Drop ``model`` from memory now."""


@runtime_checkable
class AgentRunnerPort(Protocol):
    """Runs one queued job with a tool-using agent (Goose, Claude) instead of a bare model.

    ``task`` carries ``job_id``, ``workflow_type``, ``repo_slug`` and ``payload``.
    """

    def run(self, task: Mapping[str, Any]) -> JobResult:
        """Run the task to completion and report what the agent produced."""
