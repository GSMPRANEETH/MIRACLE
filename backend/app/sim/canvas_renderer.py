"""Canvas 2D renderer (SIM=canvas, the default): arch.md §8.

The browser draws on a <canvas>. This renderer turns an engine snapshot into the frame streamed over
/ws/sim, which keeps the frozen WS contract `{t, vehicles: [{id, x, y, z, path, status, task_id}], events}`
and adds the static scene (grid, zones, blocked cells, corridors) the canvas needs to draw.
"""
from typing import Any


CONTRACT_VEHICLE_KEYS = ("id", "x", "y", "z", "path", "status", "task_id")


class CanvasRenderer:
    name = "canvas"
    available = True

    def render(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        missing = [key for key in ("t", "vehicles", "events") if key not in snapshot]
        if missing:
            raise ValueError(f"Snapshot is missing {', '.join(missing)}.")
        for vehicle in snapshot["vehicles"]:
            absent = [key for key in CONTRACT_VEHICLE_KEYS if key not in vehicle]
            if absent:
                raise ValueError(f"Vehicle {vehicle.get('id')} is missing {', '.join(absent)}.")
        return {**snapshot, "renderer": self.name}

    def close(self) -> None:
        pass
