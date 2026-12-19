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


@unittest.skipUnless(find_spec("cv2"), "OpenCV is required")
class CameraTest(unittest.TestCase):
    def test_cameras_report_calibrated_obstacle_cells(self):
        for camera in CAMERA_IDS:
            with self.subTest(camera=camera):
                frame = capture(camera, [(18, 7), (1, 22)], kind="person")
                result = detect_obstacles(frame, camera)
                self.assertEqual(result["blocked_cells"], [[1, 22], [18, 7]])
                self.assertEqual([entry["obstacle_type"] for entry in result["detections"]], ["person", "person"])
                self.assertTrue(all(entry["confidence"] >= 0.7 for entry in result["detections"]))
        self.assertEqual(detect_obstacles(capture("cam-1", []), "cam-1")["blocked_cells"], [])

    def test_stream_yields_a_real_jpeg(self):
        stream = mjpeg_stream("cam-1", lambda: [(1, 2)])
        packet = next(stream)
        self.assertTrue(packet.startswith(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n\xff\xd8"))
        self.assertTrue(packet.endswith(b"\xff\xd9\r\n"))
        stream.close()
