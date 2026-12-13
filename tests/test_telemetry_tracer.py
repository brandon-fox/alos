"""Unit tests for the in-memory telemetry tracer."""

import pytest
from pydantic import ValidationError

import alos.application.ports.outbound as ports
from alos.logs.telemetry import TelemetryTracer


@pytest.mark.mocked
def test_in_memory_telemetry_tracer() -> None:
    """Enforce TelemetryPort on the tracer and render its metrics."""
    tr = TelemetryTracer()
    assert isinstance(tr, ports.TelemetryPort)
    with tr.span("op") as sp, pytest.raises(ValidationError):
        setattr(sp, "".join(["bad"]), 1)
    tr.observe_histogram("h1", tr.set_gauge("g1", tr.inc_counter("c1")))
    assert "# TYPE h1 histogram" in tr.render_prometheus()
