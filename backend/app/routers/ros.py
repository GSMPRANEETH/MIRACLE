"""ROS 2 Humble bridge: POST /ros/bridge/start and GET /ros/topics."""
import asyncio
import importlib.util
import os
import sys

from fastapi import APIRouter, Depends, HTTPException

from ..ros_bridge.worker import topic_specs
from ..runtime import Runtime, authorize, runtime

router = APIRouter(dependencies=[Depends(authorize)])


@router.get("/ros/topics")
def ros_topics(rt: Runtime = Depends(runtime)):
    status = rt.telemetry.ros_status()
    return {"running": status["running"], "topics": status.get("topics") or topic_specs()}


@router.post("/ros/bridge/start")
async def start_ros(rt: Runtime = Depends(runtime)):
    status = ros_topics(rt)
    if status["running"]:
        return status
    if os.environ.get("ROS_DISTRO") != "humble" or importlib.util.find_spec("rclpy") is None or not rt.settings.mqtt_broker:
        raise HTTPException(503, "Start the ROS 2 Humble bridge service with the MQTT broker configured.")
    if rt.ros_worker is None or rt.ros_worker.returncode is not None:
        rt.ros_worker = await asyncio.create_subprocess_exec(sys.executable, "-m", "app.ros_bridge.worker",
                                                             env={**os.environ, "MQTT_BROKER": rt.settings.mqtt_broker})
    return {**status, "starting": True}
