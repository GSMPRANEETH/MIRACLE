"""Allocate Agent: the deterministic, explainable vehicle scorer from arch.md §7.

    candidates = vehicles where capacity_kg >= weight and status in (idle, en_route, sim)
    score(v)   = manhattan_dist(v, pickup) + battery_penalty(v) - urgency_bonus(priority)
    pick min score; if none -> warning, task stays queued

arch.md writes "- battery_penalty(v)", but subtracting a penalty would favour low batteries, which
contradicts its own rule that "low battery [is] deprioritized". The penalty is therefore added.
The urgency bonus is the same for every candidate of one task, so it ranks competing tasks
(urgent tasks claim forklifts first) rather than changing which forklift one task gets.
Forklifts already carrying a load are skipped because they cannot take work until they drop off.
"""
import asyncio
from collections.abc import Container
from dataclasses import dataclass

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from .state import ENGINE, PipelineState


AVAILABLE = {"idle", "en_route", "sim"}
URGENCY_BONUS = {"urgent": 20, "high": 10, "normal": 0}
LOW_BATTERY_PCT = 50


@dataclass(frozen=True)
class Candidate:
    id: int
    code: str
    x: int
    y: int
    capacity_kg: int
    battery_pct: int
    status: str
    loaded: bool = False


@dataclass(frozen=True)
class Allocation:
    vehicle_id: int
    vehicle_code: str
    capacity_kg: int
    battery_pct: int
    distance_m: int
    score: int

    @property
    def reason(self) -> str:
        return (f"{self.vehicle_code} ({self.capacity_kg} kg, {self.battery_pct}% battery, "
                f"{self.distance_m} m away): closest capable forklift")

    def info(self) -> dict:
        return {"vehicle_id": self.vehicle_id, "vehicle_code": self.vehicle_code, "capacity_kg": self.capacity_kg,
                "battery_pct": self.battery_pct, "distance_m": self.distance_m, "score": self.score,
                "reason": self.reason}


def battery_penalty(battery_pct: int) -> int:
    return max(0, LOW_BATTERY_PCT - battery_pct)


def urgency_bonus(priority: str) -> int:
    return URGENCY_BONUS.get(priority, 0)


def score_vehicles(vehicles: list[Candidate], pickup: tuple[int, int], required_kg: int,
                   priority: str, reachable: Container[tuple[int, int]] | None = None) -> list[Allocation]:
    """Return every capable forklift, best (lowest score, then lowest id) first.

    `reachable` holds the cells with an open path to the pickup; a forklift walled in by blocked cells
    is not a candidate even if it is close.
    """
    ranked = []
    for vehicle in vehicles:
        if vehicle.capacity_kg < required_kg or vehicle.status not in AVAILABLE or vehicle.loaded:
            continue
        if reachable is not None and (vehicle.x, vehicle.y) not in reachable:
            continue
        distance = abs(vehicle.x - pickup[0]) + abs(vehicle.y - pickup[1])
        score = distance + battery_penalty(vehicle.battery_pct) - urgency_bonus(priority)
        ranked.append(Allocation(vehicle.id, vehicle.code, vehicle.capacity_kg, vehicle.battery_pct, distance, score))
    return sorted(ranked, key=lambda allocation: (allocation.score, allocation.vehicle_id))


class AllocateConfig(FunctionBaseConfig, name="miracle_allocate"):
    pass


@register_function(config_type=AllocateConfig)
async def allocate_agent(_: AllocateConfig, _builder: Builder):
    async def run(state: PipelineState) -> PipelineState:
        engine = ENGINE.get()
        task_id, duplicate = await asyncio.to_thread(engine.enqueue, state.text, state.draft)
        allocation, warnings = None, []
        if not duplicate:
            allocation = await asyncio.to_thread(engine.allocate, task_id)
            if allocation is None:
                warnings.append("No capable forklift is available. The task stays queued.")
        return state.model_copy(update={"task_id": task_id, "duplicate": duplicate,
                                        "allocation": allocation.info() if allocation else None,
                                        "warnings": state.warnings + warnings})

    yield FunctionInfo.from_fn(run)
