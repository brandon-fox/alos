"""Composition root assembling ALOSSettings into Hexagonal Ring 2/3 components (FR-3608)."""

from __future__ import annotations

from dataclasses import dataclass, field

import alos.adapters.outbound.audit as _aud
from alos.config.settings import ALOSSettings
from alos.core.config import ALOSConfig
from alos.db.session import DatabaseManager


@dataclass
class BootstrapContainer:
    """Settings, telemetry and a lazy database for the `db` and `health` commands."""

    settings: ALOSConfig
    tracer: _aud.InMemoryTelemetryAdapter
    _db: DatabaseManager | None = field(default=None, init=False, repr=False)

    @classmethod
    def build(cls, settings: ALOSSettings | None = None) -> BootstrapContainer:
        """Resolve settings and the telemetry adapter; the database opens lazily."""
        kw = settings.model_dump() if settings and not isinstance(settings, ALOSConfig) else {}
        cfg = settings if isinstance(settings, ALOSConfig) else ALOSConfig(**kw)
        tr = _aud.InMemoryTelemetryAdapter(cfg.telemetry_log_path, enabled=cfg.telemetry_enabled)
        return cls(cfg, tr)

    def get_db(self) -> DatabaseManager:
        """Lazily initialize and return DatabaseManager bound to settings.database_url."""
        if self._db is None:
            self._db = DatabaseManager(db_url=self.settings.database_url)
        return self._db

    def close(self) -> None:
        """Dispose lazily initialized database connections and flush runtime resources."""
        if self._db is not None:
            self._db.engine.dispose()
            self._db = None

    def dispose(self) -> None:
        """Alias for close() supporting explicit resource disposal contracts."""
        self.close()

    def __enter__(self) -> BootstrapContainer:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
