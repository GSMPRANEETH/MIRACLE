"""OpenCV: GET /cv/feed/{camera_id} (simulated RTSP as MJPEG) and POST /cv/detect (obstacles → blocked cells)."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..cv.camera_sim import capture, mjpeg_stream, require_camera
from ..cv.detector import detect_obstacles
from ..models import CvDetection
from ..runtime import Runtime, authorize, runtime
from ..schemas import CameraRequest, DomainError

router = APIRouter(dependencies=[Depends(authorize)])


def camera_cells(rt: Runtime, camera_id: str) -> list[tuple[int, int]]:
    with rt.sessions() as session:
        last = session.scalar(select(CvDetection).where(CvDetection.camera_id == camera_id)
                              .order_by(CvDetection.id.desc()).limit(1))
        return [tuple(cell) for cell in last.blocked_cells] if last else []


@router.get("/cv/feed/{camera_id}")
def camera(camera_id: str, rt: Runtime = Depends(runtime)):
    grid = rt.grid
    try:
        require_camera(camera_id)
        capture(camera_id, (), width=grid.width, height=grid.height)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    feed = mjpeg_stream(camera_id, lambda: camera_cells(rt, camera_id), width=grid.width, height=grid.height)
    return StreamingResponse(feed, media_type="multipart/x-mixed-replace; boundary=frame")


@router.post("/cv/detect")
async def detect(body: CameraRequest, rt: Runtime = Depends(runtime)):
    grid = rt.grid
    try:
        require_camera(body.camera_id)
        cells = [body.cell] if body.cell is not None else (camera_cells(rt, body.camera_id) if body.apply else [])
        if not cells:
            # Demo injection: drop a pallet on a cell some forklift will cross soon, else on corridor B.
            snapshot = rt.engine.snapshot()
            occupied = {(v["x"], v["y"]) for v in snapshot["vehicles"]}
            blocked_now = {tuple(cell) for cell in snapshot["blocked_cells"]}
            future = [(step["x"], step["y"]) for v in snapshot["vehicles"] for step in v["path"][12:]]
            fallback = sorted(grid.lane_cells("LANE_NORTH_WEST"))
            cell = next((point for point in [*future, *fallback] if point not in occupied | blocked_now), None)
            cells = [cell] if cell is not None else []
        if any(cell not in grid.walkable for cell in cells):
            raise DomainError("Place the test obstacle on an open warehouse cell.")
        frame = await asyncio.to_thread(capture, body.camera_id, cells, width=grid.width, height=grid.height)
        result = await asyncio.to_thread(detect_obstacles, frame, body.camera_id, width=grid.width, height=grid.height)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    with rt.sessions.begin() as session:
        for detection in result["detections"]:
            session.add(CvDetection(**detection))
    rt.telemetry.publish("cv/detections", result)
    if body.apply and result["blocked_cells"]:
        cells = [tuple(cell) for cell in result["blocked_cells"]]
        if await asyncio.to_thread(rt.engine.change_blocked, cells, True, f"cv:{body.camera_id}"):
            await rt.monitor("cv_obstacle")
    return result
