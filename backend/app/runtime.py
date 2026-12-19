"""Process-wide services shared by the routers: settings, database, engine, telemetry and the NeMo workflow."""
import asyncio
from dataclasses import dataclass, field
from hmac import compare_digest
from typing import Any

from fastapi import Header, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .models import Vehicle
from .nemo_agents.workflow import PipelineState, invoke
from .sim.engine import FleetEngine
from .sim.grid import WarehouseGrid
from .telemetry import WarehouseTelemetry


@dataclass
class Runtime:
    settings: Settings
    sessions: sessionmaker[Session]
    grid: WarehouseGrid
    engine: FleetEngine
    telemetry: WarehouseTelemetry
    workflow: Any = None
    frame: dict[str, Any] | None = None
    ros_worker: asyncio.subprocess.Process | None = None
    published_event: int = field(default=0)

    def allowed(self, key: str) -> bool:
        return not self.settings.api_key or compare_digest(key.encode(), self.settings.api_key.encode())

    async def run(self, state: PipelineState) -> PipelineState:
        return await invoke(self.workflow, self.engine, state)

    async def monitor(self, reason: str) -> PipelineState:
        """Send a fleet event to the Monitor Agent, which triggers a re-optimization."""
        return await self.run(PipelineState(reason=reason))

    def result(self, task: dict | None, plan: dict | None, warnings: list[str],
               allocation: dict | None = None) -> dict[str, Any]:
        """The /chat response contract: {task, allocation, plan, warnings[]}."""
        if allocation is None and task is not None and task["vehicle_id"] is not None:
            with self.sessions() as session:
                if vehicle := session.get(Vehicle, task["vehicle_id"]):
                    allocation = {"vehicle_id": vehicle.id, "vehicle_code": vehicle.code,
                                  "capacity_kg": vehicle.capacity_kg, "battery_pct": vehicle.battery_pct}
        return {"task": task, "allocation": allocation, "plan": plan, "warnings": warnings}


def runtime(request: Request) -> Runtime:
    return request.app.state.runtime


def authorize(request: Request, x_api_key: str = Header(default="")) -> None:
    """X-API-Key auth (arch.md §6). The MJPEG feed may pass ?key= because <img> cannot send headers."""
    candidate = x_api_key or (request.query_params.get("key", "") if request.url.path.startswith("/cv/feed/") else "")
    if not runtime(request).allowed(candidate):
        raise HTTPException(401, "Enter the demo API key.")
