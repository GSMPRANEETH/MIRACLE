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


class RosBridgeTest(unittest.TestCase):
    def test_topics_match_the_simulated_namespace(self):
        topics = topic_specs()
        self.assertEqual({entry["name"] for entry in topics}, {
            "/miracle_sim/cmd_vel", "/miracle_sim/fleet_status", "/miracle_sim/odom",
            "/miracle_sim/battery", "/miracle_sim/lidar",
        })
        self.assertEqual(broker_address("mosquitto:1883"), ("mosquitto", 1883))
        self.assertEqual(broker_address("mqtt://localhost"), ("localhost", 1883))

    def test_publishers_mirror_positions_battery_and_zero_velocity(self):
        def message():
            return SimpleNamespace(header=SimpleNamespace(), pose=SimpleNamespace(pose=SimpleNamespace(
                position=SimpleNamespace(), orientation=SimpleNamespace())))

        modules = {
            "geometry_msgs.msg": SimpleNamespace(Twist=lambda: SimpleNamespace(linear=SimpleNamespace(x=0))),
            "nav_msgs.msg": SimpleNamespace(Odometry=message),
            "sensor_msgs.msg": SimpleNamespace(BatteryState=message),
            "std_msgs.msg": SimpleNamespace(String=SimpleNamespace),
        }
        node = MagicMock()
        publishers = {topic: MagicMock() for topic in ("cmd_vel", "fleet_status", "odom", "battery")}
        node.create_publisher.side_effect = lambda _, topic, __: publishers[topic]
        with patch.dict("sys.modules", modules):
            FleetPublisher(node).publish({"vehicles": [{"id": "FLT-03", "x": 7, "y": 12, "battery_pct": 85}]})
        self.assertEqual(publishers["cmd_vel"].publish.call_args.args[0].linear.x, 0)
        odometry = publishers["odom"].publish.call_args.args[0]
        self.assertEqual((odometry.child_frame_id, odometry.pose.pose.position.y), ("FLT-03", 12))
        self.assertEqual(publishers["battery"].publish.call_args.args[0].percentage, 0.85)

    def test_subscriber_reports_valid_battery_and_lidar_measurements(self):
        modules = {
            "nav_msgs.msg": SimpleNamespace(Odometry=object),
            "rclpy.qos": SimpleNamespace(qos_profile_sensor_data=10),
            "sensor_msgs.msg": SimpleNamespace(BatteryState=object, LaserScan=object),
        }
        node = MagicMock()
        events = []
        captured_callbacks = {}

        def record_callback(_, topic, callback, __):
            captured_callbacks[topic] = callback

        node.create_subscription.side_effect = record_callback
        with patch.dict("sys.modules", modules):
            subscribe(node, events.append)
        header = SimpleNamespace(frame_id="FLT-03")
        captured_callbacks["battery"](SimpleNamespace(header=header, percentage=0.82))
        captured_callbacks["lidar"](SimpleNamespace(header=header, ranges=[float("inf"), 0.1, 2.1],
                                                    range_min=0.2, range_max=9))
        self.assertEqual([entry["kind"] for entry in events], ["battery", "lidar"])
        self.assertEqual(events[0]["battery_pct"], 82)
        self.assertEqual(events[1]["nearest_m"], 2.1)
