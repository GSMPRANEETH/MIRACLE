"""NVIDIA NeMo Agent Toolkit workflow: parse → validate → allocate → optimize → simulate; monitor ↔ optimize.

workflow.yml names the six registered agents. Importing the agent modules registers them.
"""
from pathlib import Path

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig
from nat.runtime.loader import load_workflow

from . import allocate_agent, monitor_agent, optimize_agent, parse_agent, simulate_agent, validate_agent  # noqa: F401
from .state import ENGINE, PipelineState


WORKFLOW_CONFIG = Path(__file__).with_name("workflow.yml")
DISPATCH = ("parse", "validate", "allocate", "optimize", "simulate")

__all__ = ["DISPATCH", "WORKFLOW_CONFIG", "PipelineState", "invoke", "load_workflow"]


class WorkflowConfig(FunctionBaseConfig, name="miracle_fleet_workflow"):
    pass


@register_function(config_type=WorkflowConfig)
async def fleet_workflow(_: WorkflowConfig, builder: Builder):
    dispatch = [await builder.get_function(name) for name in DISPATCH]
    monitor = await builder.get_function("monitor")

    async def run(state: PipelineState) -> PipelineState:
        if state.reason:
            return await monitor.ainvoke(state, to_type=PipelineState)
        for agent in dispatch:
            state = await agent.ainvoke(state, to_type=PipelineState)
        return state

    yield FunctionInfo.from_fn(run)


async def invoke(workflow, engine, state: PipelineState) -> PipelineState:
    token = ENGINE.set(engine)
    try:
        async with workflow.run(state) as runner:
            return await runner.result(to_type=PipelineState)
    finally:
        ENGINE.reset(token)
