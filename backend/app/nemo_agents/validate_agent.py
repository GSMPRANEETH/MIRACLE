"""Validate Agent: ZoneLookupTool and CapacityCheckTool from arch.md §7.

Resolves names and aliases to zone codes, rejects unknown zones and corridors, and rejects loads that
no registered forklift could ever carry. A capable forklift that is merely busy is the Allocate Agent's
concern, so the task can still queue.
"""
import asyncio

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from .state import ENGINE, PipelineState


class ValidateConfig(FunctionBaseConfig, name="miracle_validate"):
    pass


@register_function(config_type=ValidateConfig)
async def validate_agent(_: ValidateConfig, _builder: Builder):
    async def run(state: PipelineState) -> PipelineState:
        draft = await asyncio.to_thread(ENGINE.get().validate, state.draft)
        return state.model_copy(update={"draft": draft})

    yield FunctionInfo.from_fn(run)
