import unittest

from app.nemo_agents.allocate_agent import Candidate, battery_penalty, score_vehicles
from app.schemas import VehiclePatch
from tests.support import FleetCase


def fleet(*vehicles: Candidate) -> list[Candidate]:
    return list(vehicles)


class ScorerTest(unittest.TestCase):
    def test_no_capable_vehicle_returns_nothing(self):
        vehicles = fleet(Candidate(1, "FLT-01", 0, 0, 500, 90, "idle"))
        self.assertEqual(score_vehicles(vehicles, (5, 5), 800, "urgent"), [])

    def test_closest_capable_wins_and_ties_break_by_id(self):
        vehicles = fleet(Candidate(2, "FLT-02", 2, 0, 1000, 90, "idle"),
                         Candidate(1, "FLT-01", 0, 2, 1000, 90, "idle"),
                         Candidate(3, "FLT-03", 9, 9, 1000, 90, "idle"))
        ranked = score_vehicles(vehicles, (0, 0), 800, "normal")
        self.assertEqual([choice.vehicle_code for choice in ranked], ["FLT-01", "FLT-02", "FLT-03"])
        self.assertEqual(ranked[0].distance_m, 2)
        self.assertEqual(ranked, score_vehicles(list(reversed(vehicles)), (0, 0), 800, "normal"))

    def test_low_battery_is_deprioritized(self):
        vehicles = fleet(Candidate(1, "FLT-01", 1, 0, 1000, 20, "idle"),
                         Candidate(2, "FLT-02", 6, 0, 1000, 95, "idle"))
        self.assertEqual(battery_penalty(20), 30)
        self.assertEqual(score_vehicles(vehicles, (0, 0), 500, "normal")[0].vehicle_code, "FLT-02")

    def test_urgency_lowers_the_score_without_changing_the_choice(self):
        vehicles = fleet(Candidate(1, "FLT-01", 3, 0, 1000, 90, "idle"), Candidate(2, "FLT-02", 5, 0, 1000, 90, "idle"))
        normal, urgent = (score_vehicles(vehicles, (0, 0), 500, p)[0] for p in ("normal", "urgent"))
        self.assertEqual(normal.vehicle_code, urgent.vehicle_code)
        self.assertLess(urgent.score, normal.score)

    def test_down_charging_loaded_and_walled_in_vehicles_are_skipped(self):
        vehicles = fleet(Candidate(1, "FLT-01", 0, 1, 1000, 90, "down"),
                         Candidate(2, "FLT-02", 0, 2, 1000, 90, "charging"),
                         Candidate(3, "FLT-03", 0, 3, 1000, 90, "en_route", loaded=True),
                         Candidate(4, "FLT-04", 0, 4, 1000, 90, "idle"),
                         Candidate(5, "FLT-05", 0, 9, 1000, 90, "en_route"))
        ranked = score_vehicles(vehicles, (0, 0), 500, "normal", reachable={(0, 9)})
        self.assertEqual([choice.vehicle_code for choice in ranked], ["FLT-05"])
        self.assertIn("FLT-05 (1000 kg, 90% battery, 9 m away)", ranked[0].reason)


class AllocateAgentTest(FleetCase):
    def test_new_task_is_pinned_to_the_scored_forklift(self):
        result = self.chat("Move 800 kg from A3 to Dock 2, urgent, avoid corridor C")
        task = self.engine.tasks()[0]
        self.assertEqual(task["vehicle_id"], 3)
        self.assertEqual(result["plan"]["vehicle_routes"], {"3": ["A3", "DOCK2"]})

    def test_forklift_going_down_reallocates_its_queued_task(self):
        draft_text = "Move 450 kg from Dock 1 to A2, high priority"
        self.chat(draft_text)
        first = self.engine.tasks()[0]["vehicle_id"]
        self.engine.patch_vehicle(first, VehiclePatch(status="down"))
        self.engine.replan("vehicle_down")
        task = self.engine.tasks()[0]
        self.assertNotEqual(task["vehicle_id"], first)
        self.assertIn("reallocated", [event["kind"] for event in self.engine.snapshot()["events"]])


if __name__ == "__main__":
    unittest.main()
