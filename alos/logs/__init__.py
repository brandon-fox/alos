"""Logging, audit trail, and decision provenance package.

Exports resolve lazily (PEP 562). ``decision_log`` and ``system_audit`` import the audit
adapters, which import ``alos.logs.telemetry``; eager imports here made that a cycle on a
cold ``import alos.config.bootstrap``.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from alos.logs.decision_log import DecisionLogger
    from alos.logs.system_audit import SystemAuditLogger
    from alos.logs.telemetry import (
        HistogramSummary,
        SpanContext,
        TelemetryMetric,
        TelemetryTracer,
        get_active_span_context,
        global_tracer,
        parse_traceparent,
    )

_EXPORTS: dict[str, str] = {
    "DecisionLogger": "alos.logs.decision_log",
    "SystemAuditLogger": "alos.logs.system_audit",
    "HistogramSummary": "alos.logs.telemetry",
    "SpanContext": "alos.logs.telemetry",
    "TelemetryMetric": "alos.logs.telemetry",
    "TelemetryTracer": "alos.logs.telemetry",
    "get_active_span_context": "alos.logs.telemetry",
    "global_tracer": "alos.logs.telemetry",
    "parse_traceparent": "alos.logs.telemetry",
}

__all__ = [
    "DecisionLogger",
    "HistogramSummary",
    "SpanContext",
    "SystemAuditLogger",
    "TelemetryMetric",
    "TelemetryTracer",
    "get_active_span_context",
    "global_tracer",
    "parse_traceparent",
]


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value
