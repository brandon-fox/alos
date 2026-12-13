"""Unit tests for the Ring 3 in-memory telemetry adapter."""

import pytest
from pydantic import ValidationError

import alos.adapters.outbound.audit as ap
import alos.application.ports.outbound as ports


@pytest.mark.mocked
def test_in_memory_telemetry_adapter() -> None:
    """Enforce TelemetryPort on the in-memory adapter and render its metrics."""
    tr = ap.InMemoryTelemetryAdapter()
    assert isinstance(tr, ports.TelemetryPort)
    with tr.span("op") as sp, pytest.raises(ValidationError):
        setattr(sp, "".join(["bad"]), 1)
    tr.observe_histogram("h1", tr.set_gauge("g1", tr.inc_counter("c1")))
    assert "# TYPE h1 histogram" in tr.render_prometheus()
