import unittest

from app.reports import analytics
from tests.support import FleetCase


class EngineTest(FleetCase):
    def test_loaded_forklift_blocked_by_another_retries_until_delivered(self):
        # FLT-03 carries the urgent load around corridor C while FLT-01 occupies the west lane.
        self.chat("Move 800 kg from A3 to Dock 2, urgent, avoid corridor C")
        self.advance(8)
        self.chat("Move 450 kg from Dock 1 to A2, high priority")
        self.advance(2)
        self.chat("Take 1200 kg from Truck 1 to A1")
        reasons = self.advance(500)

        self.assertIn("reservation_retry", reasons)
        self.assertEqual({task["status"] for task in self.engine.tasks()}, {"done"})
        self.assertFalse(self.engine.retry_pending)

    def test_analytics_compare_the_last_batch_with_work_on_the_solver_metric(self):
        self.chat("Move 450 kg from Dock 1 to A2, high priority")
        self.chat("Move 250 kg from B1 to Dock 2")
        self.advance(500)
        self.engine.replan("idle")

        report = analytics(self.sessions, "ortools")
        self.assertGreater(report["naive_dist"], 0)
        self.assertLessEqual(report["optimized_dist"], report["naive_dist"])
        self.assertIsNotNone(report["savings_pct"])


if __name__ == "__main__":
    unittest.main()
