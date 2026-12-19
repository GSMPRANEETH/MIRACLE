"""PyTorch demand forecast and scikit-learn anomaly detection: /ml/forecast and /ml/anomalies."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from ..ml.anomaly_detect import detect_anomaly
from ..models import Event
from ..reports import forecast
from ..runtime import Runtime, authorize, runtime
from ..schemas import AnomalyRequest, TaskDraft
from ..sim.engine import record

router = APIRouter(dependencies=[Depends(authorize)])


@router.get("/ml/forecast")
def demand(rt: Runtime = Depends(runtime)):
    try:
        result = {"forecasts": forecast(rt.sessions, rt.settings.demo_mode),
                  "history_source": "includes synthetic demo history" if rt.settings.demo_mode else "warehouse requests"}
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    rt.telemetry.publish("ml/forecasts", result)
    return result


@router.post("/ml/forecast/dispatch")
async def forecast_dispatch(rt: Runtime = Depends(runtime)):
    """Turn the busiest near-term forecast into a proactive repositioning task."""
    result = await asyncio.to_thread(demand, rt)
    near_term = [row for row in result["forecasts"] if row["horizon_min"] == 15]
    best = max(near_term, default=None, key=lambda row: (row["predicted_task_count"], row["zone_id"]))
    if best is None or best["predicted_task_count"] <= 0:
        return rt.result(None, None, ["Forecast demand does not require a repositioning trip."])
    target = best["zone_id"]
    draft = TaskDraft(weight_kg=1, pickup=target, dropoff=target).model_copy(update={"weight_kg": 0})
    task_id, duplicate = await asyncio.to_thread(rt.engine.enqueue, f"Forecast reposition to {target}",
                                                draft, best["predicted_task_count"])
    allocation = None if duplicate else await asyncio.to_thread(rt.engine.allocate, task_id)
    state = None if duplicate else await rt.monitor("forecast")
    task = rt.engine.task(task_id)
    if task["status"] == "assigned":
        await asyncio.to_thread(rt.engine.set_running)
    return rt.result(task, state.plan if state else rt.engine.latest_plan(), state.warnings if state else [],
                     allocation.info() if allocation else None)


@router.get("/ml/anomalies")
def anomalies(rt: Runtime = Depends(runtime)):
    with rt.sessions() as session:
        events = list(session.scalars(select(Event).where(Event.kind == "ml_anomaly")
                                      .order_by(Event.id.desc()).limit(20)))
        return {"anomalies": [{**event.payload, "id": event.id} for event in events]}


@router.post("/ml/anomalies")
async def anomaly(body: AnomalyRequest, rt: Runtime = Depends(runtime)):
    if not any(v["id"] == body.vehicle_id for v in rt.engine.snapshot()["vehicles"]):
        raise HTTPException(404, "Forklift not found.")
    try:
        result = await asyncio.to_thread(detect_anomaly, **body.model_dump())
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    if result["is_anomaly"]:
        with rt.sessions.begin() as session:
            record(session, "ml_anomaly", **result, message="Route deviation flagged by the anomaly monitor.")
        await rt.monitor("ml_anomaly")
    return result
