"""SQLAlchemy ORM models for the AI Parking Intelligence Platform."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="viewer", nullable=False)  # admin, operator, viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    location: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    stream_url: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    stream_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="offline", nullable=False)  # online, connecting, degraded, offline
    fps: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    resolution: Mapped[str] = mapped_column(String(32), default="1280x720", nullable=False)
    last_heartbeat: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    slots: Mapped[list["SlotRecord"]] = relationship(
        back_populates="camera", cascade="all, delete-orphan"
    )


class SlotRecord(Base):
    __tablename__ = "slots"
    __table_args__ = (UniqueConstraint("camera_id", "slot_id", name="uq_camera_slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    slot_id: Mapped[str] = mapped_column(String(64), nullable=False)
    zone: Mapped[str] = mapped_column(String(64), default="default", nullable=False)
    slot_type: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)
    polygon_json: Mapped[list] = mapped_column(JSON, nullable=False)

    # Latest known occupancy state updated by inference worker
    state: Mapped[str] = mapped_column(String(32), default="FREE", nullable=False)
    occupied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    track_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vehicle_class: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    dwell_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    camera: Mapped["Camera"] = relationship(back_populates="slots")


class ParkingEventRecord(Base):
    __tablename__ = "parking_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    slot_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    zone: Mapped[str] = mapped_column(String(64), default="default", nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)  # ARRIVAL, DEPARTURE, ALERT
    track_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vehicle_class: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    dwell_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    timestamp_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class UtilizationSnapshotRecord(Base):
    __tablename__ = "utilization_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False)
    occupied: Mapped[int] = mapped_column(Integer, nullable=False)
    free: Mapped[int] = mapped_column(Integer, nullable=False)
    total_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    utilization_pct: Mapped[float] = mapped_column(Float, nullable=False)
    stale_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)
