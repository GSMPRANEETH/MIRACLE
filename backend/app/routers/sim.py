"""Simulation: GET /sim, POST /sim/start, POST /sim/block, and the 4 Hz live streams WS /ws/sim and WS /ws/mqtt."""
import asyncio
from collections.abc import Callable

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from ..config import TICK_SECONDS
from ..runtime import Runtime, authorize, runtime
from ..schemas import BlockCells

router = APIRouter()
protected = [Depends(authorize)]


@router.get("/sim", dependencies=protected)
def simulation(rt: Runtime = Depends(runtime)):
    return rt.engine.snapshot()


@router.post("/sim/start", dependencies=protected)
async def start(rt: Runtime = Depends(runtime)):
    await asyncio.to_thread(rt.engine.set_running)
    return rt.engine.snapshot()


@router.post("/sim/block", dependencies=protected)
async def block(body: BlockCells, rt: Runtime = Depends(runtime)):
    if await asyncio.to_thread(rt.engine.change_blocked, body.cells, body.blocked):
        await rt.monitor("path_blocked" if body.blocked else "path_reopened")
    return rt.engine.snapshot()


async def stream(websocket: WebSocket, frame: Callable[[], dict]) -> None:
    rt: Runtime = websocket.app.state.runtime
    if not rt.allowed(websocket.query_params.get("key", "")):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(await asyncio.to_thread(frame))
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=TICK_SECONDS)
                if message["type"] == "websocket.disconnect":
                    return
            except TimeoutError:
                pass
    except WebSocketDisconnect:
        return


@router.websocket("/ws/sim")
async def sim_socket(websocket: WebSocket):
    rt: Runtime = websocket.app.state.runtime
    # The tick loop renders one frame per tick; clients share it instead of each querying the database.
    await stream(websocket, lambda: rt.frame or rt.engine.render())


@router.websocket("/ws/mqtt")
async def mqtt_socket(websocket: WebSocket):
    rt: Runtime = websocket.app.state.runtime
    await stream(websocket, rt.telemetry.snapshot)
