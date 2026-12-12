"""Composition root for the swarm daemon's runners (spec 029, "Inference through ports").

Kept apart from ``bootstrap.py`` so the daemon does not import the planner's adapters on
start. Register a runner here, not in ``alos/swarm``.
"""

from __future__ import annotations

from alos.application.ports.swarm import AgentRunnerPort


def swarm_runners() -> dict[str, AgentRunnerPort]:
    """Agent runners the queue routes jobs to, keyed by ``workflow_type``.

    None ship yet; a Goose runner is the first candidate once this has run a clean night.
    """
    return {}
