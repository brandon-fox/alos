"""Model call tracing: decorators over the model ports and their sinks (spec 042)."""

from __future__ import annotations

import logging

from alos.adapters.outbound.tracing.decorators import (
    TracedChatModel,
    TracedInference,
    TraceDispatcher,
    job_context,
)
from alos.application.ports.outbound import ModelTracePort

_log = logging.getLogger(__name__)


def otel_tracer(endpoint: str) -> ModelTracePort | None:
    """Return the OTel sink for ``endpoint``, or None with one log line when the group is absent."""
    # The OTel group is optional (FR-4205), so its module is imported only when asked for.
    try:
        from alos.adapters.outbound.tracing.otel import OtelModelTracer
    except ImportError as exc:
        _log.warning("model tracing: OTel sink off, install the 'trace' dependency group (%s)", exc)
        return None
    return OtelModelTracer.from_endpoint(endpoint)


__all__ = [
    "TraceDispatcher",
    "TracedChatModel",
    "TracedInference",
    "job_context",
    "otel_tracer",
]
