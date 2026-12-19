from importlib.util import find_spec
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from app.cv.camera_sim import CAMERA_IDS, capture, mjpeg_stream
from app.cv.detector import detect_obstacles
from app.ml.anomaly_detect import detect_anomaly
from app.ml.demand_forecast import forecast_demand
from app.ros_bridge.publisher import FleetPublisher
from app.ros_bridge.subscriber import subscribe
from app.ros_bridge.worker import broker_address, topic_specs


@unittest.skipUnless(find_spec("torch"), "PyTorch is required")
class ForecastTest(unittest.TestCase):
    def test_sample_forecasts_are_bounded_and_repeatable(self):
        data = {"A3": [3, 5, 4, 5, 6, 7], "DOCK2": [0, 0, 0, 0, 0, 0]}
        result = forecast_demand(data)
        self.assertEqual(result, forecast_demand(data))
        self.assertEqual({row["horizon_min"] for row in result}, {15, 30, 45, 60})
        self.assertEqual(len(result), 8)
        self.assertGreater(result[0]["predicted_task_count"], result[1]["predicted_task_count"])
        self.assertTrue(all(0 <= row["predicted_task_count"] <= 12 for row in result))


@unittest.skipUnless(find_spec("sklearn"), "scikit-learn is required")


class AnomalyTest(unittest.TestCase):
    def test_isolation_forest_flags_an_outlying_deviation(self):
        baseline = detect_anomaly(vehicle_id="FLT-03", speed_mps=1.2, deviation_m=0.12, idle_seconds=0)
        deviation = detect_anomaly(vehicle_id="FLT-03", speed_mps=8, deviation_m=7, idle_seconds=700)
        self.assertFalse(baseline["is_anomaly"])
        self.assertTrue(deviation["is_anomaly"])
        self.assertLess(deviation["score"], baseline["score"])
