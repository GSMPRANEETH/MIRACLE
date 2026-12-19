"""Run the ROS 2 Humble bridge with the system Python supplied by ROS."""

import json
import os
from threading import Lock
from urllib.parse import urlsplit

from .publisher import FleetPublisher
from .subscriber import subscribe


TOPICS = {
    "cmd_vel": {"type": "geometry_msgs/msg/Twist", "direction": "publish"},
    "fleet_status": {"type": "std_msgs/msg/String", "direction": "publish"},
    "odom": {"type": "nav_msgs/msg/Odometry", "direction": "publish/subscribe"},
    "battery": {"type": "sensor_msgs/msg/BatteryState", "direction": "publish/subscribe"},
    "lidar": {"type": "sensor_msgs/msg/LaserScan", "direction": "subscribe"},
}
NAMESPACE = "/miracle_sim"


def topic_specs(namespace: str = NAMESPACE) -> list[dict]:
    return [{"name": f"{namespace.rstrip('/')}/{name}", **spec} for name, spec in TOPICS.items()]


def broker_address(value: str) -> tuple[str, int]:
    address = urlsplit(value if "://" in value else f"mqtt://{value}")
    if address.scheme != "mqtt" or not address.hostname:
        raise ValueError("The ROS bridge requires an MQTT broker address in host:port form.")
    return address.hostname, address.port or 1883


def main() -> None:
    try:
        import paho.mqtt.client as mqtt
        import rclpy
        from rclpy.executors import ExternalShutdownException
    except ImportError as error:
        raise SystemExit("Run the bridge in ROS 2 Humble with rclpy and paho-mqtt installed.") from error

    namespace = os.environ.get("ROS_NAMESPACE", NAMESPACE).strip() or NAMESPACE
    namespace = "/" + namespace.strip("/")
    if namespace == "/":
        raise SystemExit("Use a dedicated ROS_NAMESPACE for simulated fleet topics.")
    host, port = broker_address(os.environ.get("MQTT_BROKER", "localhost:1883"))
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    topics = topic_specs(namespace)
    ready = {"kind": "status", "running": True, "namespace": namespace, "topics": topics}
    stopped = {**ready, "running": False}
    client.will_set("ros/bridge", json.dumps(stopped), qos=1, retain=True)
    pending_lock = Lock()
    pending = None

    def connected(client, _userdata, _flags, reason, _properties):
        if reason == 0:
            client.subscribe("fleet/positions")
            client.publish("ros/bridge", json.dumps(ready), qos=1, retain=True)

    def position(_client, _userdata, message):
        nonlocal pending
        try:
            snapshot = json.loads(message.payload)
        except (UnicodeDecodeError, ValueError):
            return
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("vehicles"), list):
            return
        if not all(isinstance(vehicle, dict) for vehicle in snapshot["vehicles"]):
            return
        with pending_lock:
            pending = snapshot

    def report(payload: dict) -> None:
        client.publish("ros/bridge", json.dumps(payload, allow_nan=False))

    rclpy.init()
    node = rclpy.create_node("fleet_bridge", namespace=namespace)
    publisher = FleetPublisher(node)
    subscribe(node, report)

    def tick() -> None:
        nonlocal pending
        with pending_lock:
            snapshot, pending = pending, None
        if snapshot is not None:
            publisher.publish(snapshot)

    node.create_timer(0.25, tick)
    client.on_connect = connected
    client.on_message = position
    client.connect_async(host, port, 30)
    client.loop_start()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if client.is_connected():
            info = client.publish("ros/bridge", json.dumps(stopped), qos=1, retain=True)
            info.wait_for_publish(timeout=1)
        client.disconnect()
        client.loop_stop()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
