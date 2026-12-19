"""GET /analytics: per-batch naive (FIFO) vs optimized distance, savings, utilization and solver."""
from fastapi import APIRouter, Depends

from ..reports import analytics
from ..runtime import Runtime, authorize, runtime

router = APIRouter(dependencies=[Depends(authorize)])


@router.get("/analytics")
def metrics(rt: Runtime = Depends(runtime)):
    return analytics(rt.sessions, rt.settings.active_solver)
