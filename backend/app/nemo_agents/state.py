import os
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from ..schemas import TaskDraft

os.environ.setdefault("NAT_TELEMETRY_ENABLED", "false")

if TYPE_CHECKING:
    from ..sim.engine import FleetEngine


# The NeMo workflow is built once at startup; each invocation binds the engine it acts on.
ENGINE: ContextVar["FleetEngine"] = ContextVar("fleet_engine")


class PipelineState(BaseModel):
    """The message passed between the six agents."""
    text: str = ""
    reason: str = ""
    draft: TaskDraft | None = None
    task_id: int | None = None
    duplicate: bool = False
    allocation: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    task: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
