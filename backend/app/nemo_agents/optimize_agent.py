"""Optimize Agent: CuOptSolverTool with the ORToolsFallbackTool (arch.md §7).

The solver is chosen by SOLVER=cuopt|ortools with a 2 s cap; cuOpt failures fall back to OR-Tools.
Each solve also computes the naive FIFO baseline that /analytics compares against.
"""
import asyncio

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from .state import ENGINE, PipelineState


class OptimizeConfig(FunctionBaseConfig, name="miracle_optimize"):
    pass


@register_function(config_type=OptimizeConfig)
async def optimize_agent(_: OptimizeConfig, _builder: Builder):
    async def run(state: PipelineState) -> PipelineState:
        engine = ENGINE.get()
        if state.duplicate:
            plan = await asyncio.to_thread(engine.latest_plan)
            return state.model_copy(update={"plan": plan})
        result = await asyncio.to_thread(engine.replan, state.reason or "new_task")
        return state.model_copy(update={"plan": result["plan"], "warnings": state.warnings + result["warnings"]})

    yield FunctionInfo.from_fn(run)
