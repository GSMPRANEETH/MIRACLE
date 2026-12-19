"""Fleet registration: GET/POST /vehicles and PATCH /vehicles/{id} for battery and status."""
import asyncio

from fastapi import APIRouter, Depends

from ..runtime import Runtime, authorize, runtime
from ..schemas import VehicleCreate, VehiclePatch

router = APIRouter(dependencies=[Depends(authorize)])


@router.get("/vehicles")
def vehicles(rt: Runtime = Depends(runtime)):
    return rt.engine.snapshot()["vehicles"]


@router.post("/vehicles", status_code=201)
async def add_vehicle(data: VehicleCreate, rt: Runtime = Depends(runtime)):
    vehicle = await asyncio.to_thread(rt.engine.add_vehicle, data)
    await rt.monitor("vehicle_registered")
    return vehicle


@router.patch("/vehicles/{vehicle_id}")
async def update_vehicle(vehicle_id: int, patch: VehiclePatch, rt: Runtime = Depends(runtime)):
    await asyncio.to_thread(rt.engine.patch_vehicle, vehicle_id, patch)
    await rt.monitor("vehicle_down" if patch.status == "down" or patch.battery_pct == 0 else "vehicle_state_changed")
    return next(vehicle for vehicle in rt.engine.snapshot()["vehicles"] if vehicle["id"] == vehicle_id)
