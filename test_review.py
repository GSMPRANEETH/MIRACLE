import unittest

from fastapi.testclient import TestClient

from miracle.app import create_app
from miracle.instructions import InstructionParser
from miracle.models import DeliveryRequest, InstructionDraft
from miracle.simulation import SPEED_M_S, WarehouseError, WarehouseSimulation


SAMPLE = DeliveryRequest(pickup_id="DOCK_IN", dropoff_id="STORAGE_B", weight_kg=450, priority="high")


class ReviewSimulationTest(unittest.TestCase):
    def setUp(self):
        self.simulation = WarehouseSimulation()

    def test_preview_filters_capacity_and_keeps_open_and_detour_distances(self):
        preview = self.simulation.preview(SAMPLE).snapshot()
        self.assertEqual(preview["forklift_id"], "F-02")
        self.assertEqual(preview["delivery_m"], 92)
        self.assertIn("LANE_NORTH_WEST", preview["lane_ids"])
        with self.assertRaisesRegex(WarehouseError, "No available forklift"):
            self.simulation.preview(SAMPLE.model_copy(update={"weight_kg": 901}))

        self.simulation.set_lane("LANE_NORTH_WEST", True)
        self.assertEqual(self.simulation.preview(SAMPLE).snapshot()["delivery_m"], 102)

    def test_loaded_trip_reroutes_holds_and_recovers(self):
        preview = self.simulation.preview(SAMPLE)
        self.simulation.start(preview.id)
        self.simulation.advance(preview.snapshot()["approach_m"] / SPEED_M_S)
        self.simulation.set_lane("LANE_NORTH_WEST", True)
        trip = self.simulation.snapshot(False)["trip"]
        self.assertEqual(trip["status"], "to_dropoff")
        self.assertEqual(trip["remaining_m"], 102)
        self.assertIn("LANE_EAST_CONNECTOR", trip["lane_ids"])

        self.simulation.set_lane("LANE_EAST_CONNECTOR", True)
        self.simulation.advance(10)
        trip = self.simulation.snapshot(False)["trip"]
        self.assertEqual(trip["status"], "held")
        self.assertTrue(trip["loaded"])
        self.assertIsNone(trip["eta_seconds"])

        self.simulation.set_lane("LANE_EAST_CONNECTOR", False)
        self.simulation.advance(100)
        trip = self.simulation.snapshot(False)["trip"]
        self.assertEqual(trip["status"], "completed")
        self.assertEqual(trip["forklift_id"], "F-02")
        self.assertEqual([event["kind"] for event in self.simulation.events].count("picked_up"), 1)

    def test_closing_an_entered_lane_allows_arrival_at_the_next_waypoint(self):
        preview = self.simulation.preview(SAMPLE)
        self.simulation.start(preview.id)
        self.simulation.advance(1)
        self.assertEqual(self.simulation.trip.steps[0].lane_id, "LANE_OUTBOUND")
        self.simulation.set_lane("LANE_OUTBOUND", True)
        self.assertEqual(self.simulation.trip.steps[0].lane_id, "LANE_OUTBOUND")
        self.simulation.advance(9)
        self.assertEqual(self.simulation.trip.forklift.waypoint, "WP_WEST_SOUTH")
        self.assertNotIn("LANE_OUTBOUND", self.simulation.snapshot(False)["trip"]["lane_ids"])

    def test_mid_lane_closure_shows_the_detour_immediately(self):
        preview = self.simulation.preview(SAMPLE)
        self.simulation.start(preview.id)
        self.simulation.advance(preview.snapshot()["approach_m"] / SPEED_M_S + 1)
        self.assertTrue(self.simulation.trip.progress_m)
        current = self.simulation.trip.steps[0]
        self.simulation.set_lane("LANE_NORTH_WEST", True)
        lanes = self.simulation.snapshot(False)["trip"]["lane_ids"]
        self.assertEqual(lanes[0], current.lane_id)
        self.assertNotIn("LANE_NORTH_WEST", lanes)
        self.assertIn("LANE_EAST_CONNECTOR", lanes)

    def test_start_is_idempotent_and_a_lane_change_invalidates_preview(self):
        preview = self.simulation.preview(SAMPLE)
        self.simulation.set_lane("LANE_NORTH_WEST", True)
        with self.assertRaisesRegex(WarehouseError, "preview has expired"):
            self.simulation.start(preview.id)
        current = self.simulation.preview(SAMPLE)
        self.simulation.start(current.id)
        revision = self.simulation.revision
        self.simulation.start(current.id)
        self.simulation.set_lane("LANE_NORTH_WEST", True)
        self.assertEqual(self.simulation.revision, revision)
        self.simulation.reset()
        self.assertIsNone(self.simulation.snapshot(False)["trip"])
        self.assertFalse(self.simulation.blocked)


class ReviewApiTest(unittest.TestCase):
    def test_offline_form_dispatch_and_websocket(self):
        simulation = WarehouseSimulation()
        parser = InstructionParser(simulation.map, None)
        with TestClient(create_app(simulation, parser)) as client:
            result = client.post("/api/instructions/parse", json={"text": "Move a load"})
            self.assertEqual(result.status_code, 503)
            with client.websocket_connect("/ws") as websocket:
                self.assertIsNone(websocket.receive_json()["trip"])
                preview = client.post("/api/preview", json=SAMPLE.model_dump())
                self.assertEqual(preview.status_code, 200)
                start = client.post("/api/start", json={"preview_id": preview.json()["preview_id"]})
                self.assertEqual(start.status_code, 200)
                self.assertEqual(websocket.receive_json()["trip"]["forklift_id"], "F-02")
            invalid = client.post("/api/preview", json={**SAMPLE.model_dump(), "weight_kg": -1})
            self.assertEqual(invalid.status_code, 422)

    def test_gemini_draft_uses_canonical_ids_and_leaves_simulation_idle(self):
        async def mock_extract(text: str, prompt: str) -> InstructionDraft:
            self.assertIn("move", text.lower())
            self.assertIn("DOCK_IN", prompt)
            return InstructionDraft(pickup_id="DOCK_IN", dropoff_id="INVENTED", weight_kg=450,
                                    priority="high", avoid_lane_ids=["LANE_NORTH_WEST", "INVENTED"])

        simulation = WarehouseSimulation()
        parser = InstructionParser(simulation.map, mock_extract)
        with TestClient(create_app(simulation, parser)) as client:
            response = client.post("/api/instructions/parse", json={"text": "Move the load from receiving"})
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertEqual(result["draft"]["pickup_id"], "DOCK_IN")
            self.assertIsNone(result["draft"]["dropoff_id"])
            self.assertEqual(result["draft"]["avoid_lane_ids"], ["LANE_NORTH_WEST"])
            self.assertTrue(result["issues"])
            self.assertIsNone(client.get("/api/state").json()["trip"])
