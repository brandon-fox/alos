"""Abstract protocol interfaces for ALOS core components (Strangler-Fig shim -> Ring 2 ports).

Canonical Hexagonal outbound ports live in ``alos.application.ports.outbound``; legacy
dict-returning protocols remain here temporarily until Wave 3 adapters migrate.
"""

from typing import Any, Protocol, runtime_checkable

from alos.application.ports.outbound import TelemetryPort

TelemetryProtocol = TelemetryPort


@runtime_checkable
class DecisionLoggerProtocol(Protocol):
    """Protocol for architectural decision record (ADR) logging (SOLID: ISP & DIP)."""

    def log_decision(
        self,
        trigger: str,
        action: Any,
        risk_level: Any,
        decision: str,
        rationale: str,
        constitution_articles_checked: list[str],
        preferences_checked: list[str],
        corrections_checked: list[str],
        alternatives_considered: list[str],
        self_correction_rounds: int,
    ) -> dict[str, Any]:
        """Log architectural decision record."""
        ...
