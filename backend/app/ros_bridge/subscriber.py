from collections.abc import Callable
from math import isfinite


def subscribe(node, report: Callable[[dict], None]) -> list:
    from nav_msgs.msg import Odometry
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import BatteryState, LaserScan

    def odometry(message: Odometry) -> None:
        position = message.pose.pose.position
        if all(isfinite(coordinate) for coordinate in (position.x, position.y, position.z)):
            report({"kind": "odom", "vehicle_id": message.child_frame_id,
                    "x": position.x, "y": position.y, "z": position.z})

    def battery(message: BatteryState) -> None:
        if isfinite(message.percentage) and 0 <= message.percentage <= 1:
            report({"kind": "battery", "vehicle_id": message.header.frame_id,
                    "battery_pct": round(message.percentage * 100)})

    def lidar(message: LaserScan) -> None:
        distances = [meters for meters in message.ranges
                     if isfinite(meters) and message.range_min <= meters <= message.range_max]
        report({"kind": "lidar", "vehicle_id": message.header.frame_id,
                "nearest_m": min(distances, default=None)})

    return [node.create_subscription(Odometry, "odom", odometry, qos_profile_sensor_data),
            node.create_subscription(BatteryState, "battery", battery, qos_profile_sensor_data),
            node.create_subscription(LaserScan, "lidar", lidar, qos_profile_sensor_data)]
