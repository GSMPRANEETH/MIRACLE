from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


document = JSON().with_variant(JSONB(), "postgresql")
cell_array = JSON().with_variant(ARRAY(Integer(), dimensions=2), "postgresql")


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    x: Mapped[int]
    y: Mapped[int]
    z: Mapped[int] = mapped_column(default=0)
    kind: Mapped[str] = mapped_column(String(24))
    blocked: Mapped[bool] = mapped_column(default=False)
    omniverse_prim_path: Mapped[str | None]


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    capacity_kg: Mapped[int]
    battery_pct: Mapped[int] = mapped_column(default=100)
    status: Mapped[str] = mapped_column(String(24), default="idle")
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id"))
    ros_namespace: Mapped[str | None]
    max_speed_mps: Mapped[float] = mapped_column(default=1.5)
    x: Mapped[int]
    y: Mapped[int]
    z: Mapped[int] = mapped_column(default=0)
    path: Mapped[list[list[int]]] = mapped_column(cell_array, default=list)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_text: Mapped[str] = mapped_column(Text)
    weight_kg: Mapped[int]
    min_capacity_kg: Mapped[int | None]
    pickup_zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    dropoff_zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    priority: Mapped[str] = mapped_column(String(12), default="normal")
    deadline_min: Mapped[int | None]
    avoid_zones: Mapped[list[str]] = mapped_column(JSON().with_variant(ARRAY(Text()), "postgresql"), default=list)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id"))
    # The Allocate Agent's choice. The VRP solver only sequences the stops of this forklift.
    allocated_vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id"))
    route_order: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    created_tick: Mapped[int] = mapped_column(default=0)
    completed_tick: Mapped[int | None]
    forecast_demand_score: Mapped[float | None]


class RoutePlan(Base):
    __tablename__ = "route_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[UUID] = mapped_column(Uuid, default=uuid4, unique=True)
    solver: Mapped[str] = mapped_column(String(16))
    plan: Mapped[dict[str, Any]] = mapped_column(document)
    baseline_dist: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(document, default=dict)


class CvDetection(Base):
    __tablename__ = "cv_detections"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    camera_id: Mapped[str]
    zone_name: Mapped[str | None]
    obstacle_type: Mapped[str]
    bbox: Mapped[list[float]] = mapped_column(document)
    confidence: Mapped[float]
    blocked_cells: Mapped[list[list[int]]] = mapped_column(cell_array)


class MlForecast(Base):
    __tablename__ = "ml_forecasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    horizon_min: Mapped[int]
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    predicted_task_count: Mapped[int]
    model_version: Mapped[str]


class BlockedCell(Base):
    __tablename__ = "blocked_cells"
    __table_args__ = (UniqueConstraint("x", "y", "source"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    x: Mapped[int]
    y: Mapped[int]
    source: Mapped[str] = mapped_column(String(32))


class SimClock(Base):
    __tablename__ = "sim_clock"

    id: Mapped[int] = mapped_column(primary_key=True)
    tick: Mapped[int] = mapped_column(default=0)
    running: Mapped[bool] = mapped_column(default=False)
