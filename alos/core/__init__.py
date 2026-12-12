"""Core runtime orchestration, state graph, and reasoning nodes for ALOS.

Exports resolve lazily (PEP 562): ``alos.core.graph`` imports the MCP gateway, which
imports ``alos.core.protocols``; an eager import here made that a cycle on a cold
``import alos.config.bootstrap``.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from alos.core.context_assembler import ContextAssembler, ContextPayload
    from alos.core.evaluator import EvaluationResult, EvaluatorNode, RiskLevel
    from alos.core.graph import ALOSStateGraph
    from alos.core.planner import PlannerNode

_EXPORTS: dict[str, str] = {
    "ALOSStateGraph": "alos.core.graph",
    "ContextAssembler": "alos.core.context_assembler",
    "ContextPayload": "alos.core.context_assembler",
    "EvaluationResult": "alos.core.evaluator",
    "EvaluatorNode": "alos.core.evaluator",
    "PlannerNode": "alos.core.planner",
    "RiskLevel": "alos.core.evaluator",
}

__all__ = [
    "ALOSStateGraph",
    "ContextAssembler",
    "ContextPayload",
    "EvaluationResult",
    "EvaluatorNode",
    "PlannerNode",
    "RiskLevel",
]


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value
