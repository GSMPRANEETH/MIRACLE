"""FastAPI backbone: REST routers, WS/MQTT streams, the NeMo workflow host and the 250 ms simulation tick loop."""
import asyncio
import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import ROOT, TICK_SECONDS, Settings
from .db import connect, initialize
from .nemo_agents.workflow import WORKFLOW_CONFIG, load_workflow
from .routers import analytics, chat, cv, ml, ros, sim, tasks, vehicles
from .runtime import Runtime
from .schemas import DomainError
from .seed import seed
from .sim.engine import FleetEngine
from .sim.grid import WarehouseGrid
from .telemetry import WarehouseTelemetry


logger = logging.getLogger(__name__)


async def tick(rt: Runtime) -> None:
    """Advance the fleet, hand plan-breaking events to the Monitor Agent, render and broadcast."""
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            if reason := await asyncio.to_thread(rt.engine.tick):
                await rt.monitor(reason)
            rt.frame = await asyncio.to_thread(rt.engine.render)
            if rt.settings.mqtt_broker:
                rt.telemetry.publish("fleet/positions", rt.frame, remember=False)
                for event in rt.frame["events"]:
                    if event["id"] > rt.published_event:
                        rt.telemetry.publish("fleet/events", event)
                        rt.published_event = event["id"]
        except Exception:
            logger.exception("Warehouse simulation tick failed")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    sessions = connect(settings.active_database_url)
    grid = WarehouseGrid.from_file(ROOT / "warehouse.json")
    rt = Runtime(settings, sessions, grid, FleetEngine(settings, sessions, grid),
                 WarehouseTelemetry(settings.mqtt_broker))

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize(sessions)
        with sessions.begin() as session:
            seed(session, grid)
        rt.telemetry.start()
        try:
            async with load_workflow(WORKFLOW_CONFIG) as workflow:
                rt.workflow = workflow
                ticking = asyncio.create_task(tick(rt))
                try:
                    yield
                finally:
                    ticking.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await ticking
        finally:
            rt.telemetry.stop()
            rt.engine.renderer.close()
            if rt.ros_worker is not None and rt.ros_worker.returncode is None:
                rt.ros_worker.terminate()
                await rt.ros_worker.wait()

    app = FastAPI(title="MIRACLE Fleet Management", lifespan=lifespan)
    app.state.runtime = rt

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError):
        return JSONResponse(status_code=error.status, content={"detail": str(error)})

    @app.get("/health")
    def health():
        with sessions() as session:
            session.execute(text("SELECT 1"))
        return {"status": "ok", "solver": settings.active_solver, "sim": settings.active_sim,
                "renderer": "omniverse" if getattr(rt.engine.renderer, "available", False)
                and rt.engine.renderer.name == "omniverse" else "canvas"}

    for module in (chat, tasks, vehicles, sim, analytics, cv, ml, ros):
        app.include_router(module.router)
    return app


app = create_app()
