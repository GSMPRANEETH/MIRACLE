"""POST /chat (and POST /tasks): natural language → NeMo workflow → {task, allocation, plan, warnings[]}."""
from fastapi import APIRouter, Depends

from ..nemo_agents.workflow import PipelineState
from ..runtime import Runtime, authorize, runtime
from ..schemas import ChatRequest
from ..seed import DEMOS

router = APIRouter(dependencies=[Depends(authorize)])


@router.post("/chat")
@router.post("/tasks")
async def chat(body: ChatRequest, rt: Runtime = Depends(runtime)):
    result = await rt.run(PipelineState(text=body.text))
    return rt.result(result.task, result.plan, result.warnings, result.allocation)


@router.get("/demo")
def demo(rt: Runtime = Depends(runtime)):
    return {"examples": DEMOS, "demo_mode": rt.settings.demo_mode}
