import json
from math import isfinite


class FleetPublisher:
    def __init__(self, node):
        from geometry_msgs.msg import Twist
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import BatteryState
        from std_msgs.msg import String

        self.node = node
        self.Twist, self.Odometry, self.BatteryState, self.String = Twist, Odometry, BatteryState, String
        self.velocity = node.create_publisher(Twist, "cmd_vel", 10)
        self.status = node.create_publisher(String, "fleet_status", 10)
        self.odometry = node.create_publisher(Odometry, "odom", 10)
        self.battery = node.create_publisher(BatteryState, "battery", 10)

    def publish(self, snapshot: dict) -> None:
        vehicles = snapshot.get("vehicles", [])
        stamp = self.node.get_clock().now().to_msg()
        self.status.publish(self.String(data=json.dumps({"source": "simulation", "vehicles": vehicles})))

        # The demo namespace publishes a zero command while fleet movement comes from the simulator.
        self.velocity.publish(self.Twist())
        for vehicle in vehicles:
            code = str(vehicle.get("code") or vehicle.get("id") or "forklift")
            odometry = self.Odometry()
            odometry.header.stamp = stamp
            odometry.header.frame_id = "map"
            odometry.child_frame_id = code
            odometry.pose.pose.orientation.w = 1.0
            for axis in ("x", "y", "z"):
                coordinate = vehicle.get(axis, 0)
                if isinstance(coordinate, (int, float)) and isfinite(coordinate):
                    setattr(odometry.pose.pose.position, axis, float(coordinate))
            self.odometry.publish(odometry)

            battery_pct = vehicle.get("battery_pct")
            if isinstance(battery_pct, (int, float)) and isfinite(battery_pct) and 0 <= battery_pct <= 100:
                battery = self.BatteryState()
                battery.header.stamp = stamp
                battery.header.frame_id = code
                battery.present = True
                battery.percentage = battery_pct / 100
                self.battery.publish(battery)
