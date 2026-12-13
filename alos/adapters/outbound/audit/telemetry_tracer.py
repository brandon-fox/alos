"""Driven telemetry adapter implementing TelemetryPort with W3C tracing & Prometheus export."""

from typing import Any

from alos.logs.telemetry import TelemetryTracer, global_tracer


class InMemoryTelemetryAdapter(TelemetryTracer):
    """Hexagonal Ring 3 TelemetryPort adapter preserving W3C spans and Prometheus metrics."""

    def observe_histogram(self, n: str, val: float, labels: Any = None, buckets: Any = None) -> Any:
        """Observe a value on a named histogram metric matching TelemetryPort."""
        return super().observe_histogram(n, val, labels=labels, buckets=buckets)


__all__ = ["InMemoryTelemetryAdapter", "TelemetryTracer", "global_tracer"]
