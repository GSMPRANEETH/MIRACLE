import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

from .instructions import InstructionParser, InstructionUnavailable, gemini_extractor
from .models import DeliveryRequest
from .simulation import WarehouseError, WarehouseSimulation


DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
TICK_SECONDS = 0.125
SIMULATION_RATE = 4


class InstructionText(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class StartDelivery(BaseModel):
    preview_id: str


class LaneClosure(BaseModel):
    blocked: bool


def create_app(
    simulation: WarehouseSimulation | None = None, parser: InstructionParser | None = None,
) -> FastAPI:
    simulation = simulation or WarehouseSimulation()
    if parser is None:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        model = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-flash-latest"
        parser = InstructionParser(simulation.map, gemini_extractor(key, model) if key else None)

    async def tick() -> None:
        while True:
            await asyncio.sleep(TICK_SECONDS)
            simulation.advance(TICK_SECONDS * SIMULATION_RATE)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        clock = asyncio.create_task(tick())
        print(
            "\n"
            "MIRACLE – Intelligent Warehouse Fleet Management\n"
            "Application startup status: READY\n"
            "Fleet optimization and dynamic routing system: active\n"
            "Review dashboard: http://127.0.0.1:8000\n",
            flush=True,
        )
        try:
            yield
        finally:
            clock.cancel()
            with suppress(asyncio.CancelledError):
                await clock

    app = FastAPI(title="MIRACLE Warehouse", lifespan=lifespan)

    def snapshot():
        return simulation.snapshot(parser.available)

    @app.exception_handler(WarehouseError)
    async def warehouse_error(_: Request, error: WarehouseError):
        return JSONResponse(status_code=error.status, content={"detail": str(error)})

    @app.get("/api/state")
    async def state():
        return snapshot()

    @app.post("/api/instructions/parse")
    async def parse(body: InstructionText):
        try:
            draft = await parser.parse(body.text)
        except InstructionUnavailable as error:
            raise HTTPException(503, str(error)) from error
        return {"draft": draft.model_dump(exclude={"issues"}), "issues": draft.issues}

    @app.post("/api/preview")
    async def preview(delivery: DeliveryRequest):
        return simulation.preview(delivery).snapshot()

    @app.post("/api/start")
    async def start(body: StartDelivery):
        simulation.start(body.preview_id)
        return snapshot()

    @app.put("/api/lanes/{lane_id}/closure")
    async def closure(lane_id: str, body: LaneClosure):
        simulation.set_lane(lane_id, body.blocked)
        return snapshot()

    @app.post("/api/reset")
    async def reset():
        simulation.reset()
        return snapshot()

    @app.websocket("/ws")
    async def updates(websocket: WebSocket):
        await websocket.accept()
        sent_revision = -1
        try:
            while True:
                if simulation.revision != sent_revision:
                    data = snapshot()
                    await websocket.send_json(data)
                    sent_revision = data["revision"]
                try:
                    message = await asyncio.wait_for(websocket.receive(), timeout=TICK_SECONDS)
                except TimeoutError:
                    continue
                if message["type"] == "websocket.disconnect":
                    return
        except WebSocketDisconnect:
            return

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    async def index():
        page = DIST / "index.html"
        if not page.is_file():
            raise HTTPException(503, "Build the review UI with npm --prefix web run build.")
        return FileResponse(page)

    return app


app = create_app()
