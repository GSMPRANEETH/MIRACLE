"""GET /tasks and PATCH /tasks/{id}: cancelling frees the forklift and triggers a re-optimization."""
import asyncio

from fastapi import APIRouter, Depends

from ..runtime import Runtime, authorize, runtime
from ..schemas import TaskPatch

router = APIRouter(dependencies=[Depends(authorize)])


@router.get("/tasks")
def tasks(rt: Runtime = Depends(runtime)):
    return rt.engine.tasks()


@router.patch("/tasks/{task_id}")
async def patch_task(task_id: int, patch: TaskPatch, rt: Runtime = Depends(runtime)):
    if await asyncio.to_thread(rt.engine.patch_task, task_id, patch):
        await rt.monitor("task_cancelled" if patch.status else "priority_changed")
    return rt.engine.task(task_id)
