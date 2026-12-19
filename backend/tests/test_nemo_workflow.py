import asyncio
import unittest

from app.nemo_agents.workflow import DISPATCH, WORKFLOW_CONFIG, PipelineState, invoke, load_workflow
from tests.support import FleetCase


class NemoWorkflowTest(FleetCase):
    """Runs the real NVIDIA NeMo Agent Toolkit workflow from workflow.yml, not the agents in isolation."""

    def run_workflow(self, *states: PipelineState) -> list[PipelineState]:
        async def run():
            async with load_workflow(WORKFLOW_CONFIG) as workflow:
                return [await invoke(workflow, self.engine, state) for state in states]
        return asyncio.run(run())

    def test_workflow_yml_wires_the_six_agents(self):
        config = WORKFLOW_CONFIG.read_text()
        for agent in ("parse", "validate", "allocate", "optimize", "monitor", "simulate"):
            self.assertIn(f"_type: miracle_{agent}", config)
        self.assertEqual(DISPATCH, ("parse", "validate", "allocate", "optimize", "simulate"))

    def test_parse_validate_allocate_optimize_simulate_returns_a_valid_route_plan(self):
        [result] = self.run_workflow(PipelineState(text="Move 800 kg from A3 to Dock 2, urgent, avoid corridor C"))

        self.assertEqual(result.draft.pickup, "A3")
        self.assertEqual(result.draft.dropoff, "DOCK2")
        self.assertEqual(result.draft.avoid_zones, ["CORRIDOR_C"])
        self.assertEqual(result.allocation["vehicle_code"], "FLT-03")
        self.assertIn("closest capable forklift", result.allocation["reason"])
        self.assertEqual(result.plan["solver"], "ortools")
        self.assertEqual(result.plan["vehicle_routes"], {"3": ["A3", "DOCK2"]})
        self.assertGreater(result.plan["total_dist"], 0)
        self.assertEqual(result.task["status"], "assigned")
        self.assertTrue(self.engine.snapshot()["running"])

    def test_monitor_reoptimizes_on_an_event_and_repeated_text_is_deduplicated(self):
        text = "Move 450 kg from Dock 1 to A2, high priority"
        first, again, monitored = self.run_workflow(PipelineState(text=text), PipelineState(text=text),
                                                    PipelineState(reason="path_blocked"))
        self.assertTrue(again.duplicate)
        self.assertEqual(again.task_id, first.task_id)
        self.assertIsNone(again.allocation)
        self.assertEqual(len(self.engine.tasks()), 1)
        self.assertIsNotNone(monitored.plan)
        reasons = [event["payload"].get("reason") for event in self.engine.snapshot()["events"]
                   if event["kind"] == "reopt"]
        self.assertEqual(reasons[-1], "path_blocked")


if __name__ == "__main__":
    unittest.main()
