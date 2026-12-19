"""Monitor Agent: EventConsumerTool for path_blocked, new_task, vehicle_down, cv_obstacle and ml_anomaly.

Every fleet event that can invalidate the current plan arrives here with its reason. The agent hands
it to the Optimize Agent for a full re-solve, which also re-scores tasks whose forklift is unavailable.
"""
from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from .state import PipelineState


TOPICS = ("path_blocked", "path_reopened", "new_task", "vehicle_down", "vehicle_state_changed",
          "vehicle_registered", "task_cancelled", "priority_changed", "cv_obstacle", "ml_anomaly",
          "forecast", "delivery", "congestion", "reservation_retry")


class MonitorConfig(FunctionBaseConfig, name="miracle_monitor"):
    pass


@register_function(config_type=MonitorConfig)
async def monitor_agent(_: MonitorConfig, builder: Builder):
    optimize = await builder.get_function("optimize")

    async def run(state: PipelineState) -> PipelineState:
        return await optimize.ainvoke(state, to_type=PipelineState)

    yield FunctionInfo.from_fn(run)
