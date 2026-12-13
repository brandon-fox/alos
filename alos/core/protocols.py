"""Abstract protocol interfaces for ALOS core components (Strangler-Fig shim -> Ring 2 ports).

Canonical Hexagonal outbound ports live in ``alos.application.ports.outbound``; legacy
dict-returning protocols remain here temporarily until Wave 3 adapters migrate.
"""

from alos.application.ports.outbound import TelemetryPort

TelemetryProtocol = TelemetryPort
