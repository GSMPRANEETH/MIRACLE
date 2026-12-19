import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.sim.canvas_renderer import CanvasRenderer
from app.sim.omniverse_bridge import OmniverseBridge, forklift_prim, make_renderer
from tests.support import FleetCase


SNAPSHOT = {
    "t": 3, "events": [],
    "zones": [{"code": "A3", "x": 28, "y": 21, "z": 0, "omniverse_prim_path": "/World/Zones/A3"}],
    "vehicles": [{"id": 3, "code": "FLT-03", "x": 28, "y": 20, "z": 0, "path": [], "status": "en_route",
                  "task_id": 1}],
}


def fake_kit(valid_prims: set[str] | None = None) -> dict:
    valid = valid_prims or set()
    stage = MagicMock()
    stage.GetPrimAtPath.side_effect = lambda path: SimpleNamespace(IsValid=lambda: path in valid)
    usd = MagicMock()
    usd.get_context.return_value.get_stage.return_value = stage
    gf = SimpleNamespace(Vec3d=lambda x, y, z: (x, y, z))
    return {"omni.usd": usd, "omni.kit.commands": MagicMock(), "pxr.Gf": gf}


class CanvasRendererTest(unittest.TestCase):
    def test_frame_keeps_the_ws_contract(self):
        frame = CanvasRenderer().render(SNAPSHOT)
        self.assertEqual((frame["t"], frame["renderer"]), (3, "canvas"))
        with self.assertRaisesRegex(ValueError, "task_id"):
            CanvasRenderer().render({**SNAPSHOT, "vehicles": [{"id": 1, "x": 0, "y": 0, "z": 0, "path": [],
                                                               "status": "idle"}]})


class OmniverseBridgeTest(unittest.TestCase):
    def test_creates_prims_once_and_moves_forklifts_kinematically(self):
        kit = fake_kit()
        bridge = OmniverseBridge(kit)
        self.assertEqual(bridge.render(SNAPSHOT)["renderer"], "omniverse")
        bridge.render({**SNAPSHOT, "vehicles": [{**SNAPSHOT["vehicles"][0], "y": 19}]})

        calls = kit["omni.kit.commands"].execute.call_args_list
        created = [call.kwargs["prim_path"] for call in calls if call.args[0] == "CreatePrim"]
        self.assertEqual(created, ["/World/Zones/A3", forklift_prim("FLT-03")])
        moves = [call.kwargs for call in calls if call.args[0] == "TransformPrimSRT"
                 and call.kwargs["path"] == "/World/Forklifts/FLT_03"]
        # USD is Y-up: grid (x, y) maps to (x, 0, y).
        self.assertEqual([move["new_translation"] for move in moves], [(28.0, 0.0, 20.0), (28.0, 0.0, 19.0)])

    def test_missing_kit_sdk_falls_back_to_canvas(self):
        bridge = make_renderer("omniverse")
        self.assertFalse(bridge.available)
        frame = bridge.render(SNAPSHOT)
        self.assertEqual(frame["renderer"], "canvas")
        self.assertIn("Omniverse Kit SDK is not available", frame["omniverse_error"])
        self.assertIsInstance(make_renderer("canvas"), CanvasRenderer)

    def test_a_kit_error_never_stops_the_simulation(self):
        kit = fake_kit()
        kit["omni.kit.commands"].execute.side_effect = RuntimeError("stage closed")
        frame = OmniverseBridge(kit).render(SNAPSHOT)
        self.assertEqual(frame["renderer"], "canvas")
        self.assertIn("RuntimeError", frame["omniverse_error"])


class SimulateEngineTest(FleetCase):
    def test_engine_renders_live_positions_through_the_active_renderer(self):
        self.chat("Move 250 kg from B1 to Dock 2")
        self.advance(4)
        frame = self.engine.render()
        self.assertEqual(frame["renderer"], "canvas")
        moving = [vehicle for vehicle in frame["vehicles"] if vehicle["status"] == "en_route"]
        self.assertTrue(moving and moving[0]["path"])


if __name__ == "__main__":
    unittest.main()
