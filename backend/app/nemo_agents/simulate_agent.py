"""Simulate Agent: drives the active renderer (Omniverse or Canvas) and the A* reservation tick loop.

The engine has already reserved time-stamped A* paths for every forklift during optimization. This
agent starts the simulation clock for a newly assigned task and pushes the resulting scene to the
renderer selected by SIM=omniverse|canvas.
"""
import asyncio

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from .state import ENGINE, PipelineState


class SimulateConfig(FunctionBaseConfig, name="miracle_simulate"):
    pass


@register_function(config_type=SimulateConfig)
async def simulate_agent(_: SimulateConfig, _builder: Builder):
    async def run(state: PipelineState) -> PipelineState:
        if state.task_id is None:
            return state
        engine = ENGINE.get()
        task = await asyncio.to_thread(engine.task, state.task_id)
        if task["status"] == "assigned":
            await asyncio.to_thread(engine.set_running)
        await asyncio.to_thread(engine.render)
        return state.model_copy(update={"task": task})

    yield FunctionInfo.from_fn(run)
