from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


Priority = Literal["normal", "high", "urgent"]
VehicleStatus = Literal["idle", "en_route", "charging", "down", "sim"]


class DomainError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class ChatRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class TaskDraft(BaseModel):
    weight_kg: int = Field(gt=0, strict=True)
    pickup: str
    dropoff: str
    priority: Priority = "normal"
    deadline_min: int | None = Field(None, gt=0, strict=True)
    min_capacity_kg: int | None = Field(None, gt=0, strict=True)
    avoid_zones: list[str] = Field(default_factory=list)


class TaskPatch(BaseModel):
    status: Literal["cancelled", "failed"] | None = None
    priority: Priority | None = None


class VehicleCreate(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    capacity_kg: int = Field(gt=0)
    battery_pct: int = Field(100, ge=0, le=100)
    zone_id: int | None = None
    ros_namespace: str | None = None
    max_speed_mps: float = Field(1.5, gt=0, allow_inf_nan=False)


class VehiclePatch(BaseModel):
    battery_pct: int | None = Field(None, ge=0, le=100)
    status: Literal["idle", "charging", "down", "sim"] | None = None


class BlockCells(BaseModel):
    cells: list[tuple[int, int]] = Field(min_length=1, max_length=1000)
    blocked: bool = True


class CameraRequest(BaseModel):
    camera_id: str
    cell: tuple[int, int] | None = None
    apply: bool = False


class AnomalyRequest(BaseModel):
    vehicle_id: int
    speed_mps: float = Field(ge=0, allow_inf_nan=False)
    deviation_m: float = Field(ge=0, allow_inf_nan=False)
    idle_seconds: float = Field(ge=0, allow_inf_nan=False)
