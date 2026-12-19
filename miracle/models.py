from typing import Literal

from pydantic import BaseModel, Field


Priority = Literal["low", "normal", "high"]


class DeliveryRequest(BaseModel):
    pickup_id: str
    dropoff_id: str
    weight_kg: float = Field(gt=0, allow_inf_nan=False, strict=True)
    priority: Priority = "normal"
    deadline_minutes: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)
    min_capacity_kg: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)
    avoid_lane_ids: list[str] = Field(default_factory=list)


class InstructionDraft(BaseModel):
    pickup_id: str | None = None
    dropoff_id: str | None = None
    weight_kg: float | None = None
    priority: Priority = "normal"
    deadline_minutes: float | None = None
    min_capacity_kg: float | None = None
    avoid_lane_ids: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
