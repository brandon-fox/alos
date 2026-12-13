"""SQLAlchemy ORM models for the compute work queue and capacity ledger."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from alos.db.base import Base


class ComputeQueueJobModel(Base):
    """ORM representation of preemptible local compute queue jobs (Spec 032)."""

    __tablename__ = "compute_work_queue"

    job_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    repo_slug: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    workflow_type: Mapped[str] = mapped_column(String(80), nullable=False)
    model_tier: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    requires_merge: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_cloud_overflow: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    checkpoint_ns: Mapped[str | None] = mapped_column(String(160), nullable=True)
    state: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    leased_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ComputeCapacityLedgerModel(Base):
    """ORM representation of periodic capacity, queue wait, and GPU thermal ledger entries."""

    __tablename__ = "compute_capacity_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    governor_state: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    active_tier: Mapped[str | None] = mapped_column(String(50), nullable=True)
    gpu_temp_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    vram_temp_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    gpu_util_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    used_vram_mb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    managed_vram_mb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    jobs_waiting: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    jobs_done_delta: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    jobs_preempted_delta: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    jobs_overflow_delta: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    oldest_wait_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
