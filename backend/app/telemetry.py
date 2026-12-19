import json
from collections import deque
from threading import Lock
from urllib.parse import urlsplit

import paho.mqtt.client as mqtt


class WarehouseTelemetry:
    def __init__(self, address: str):
        self.client: mqtt.Client | None = None
        self.latest_ros: dict = {"running": False, "topics": []}
        self.messages: deque[dict] = deque(maxlen=40)
        self.lock = Lock()
        self.connected = False
        if address:
            host = urlsplit(address if "://" in address else f"mqtt://{address}")
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            if host.username:
                client.username_pw_set(host.username, host.password)
            if host.scheme == "mqtts":
                client.tls_set()
            client.on_connect = self.on_connect
            client.on_disconnect = self.on_disconnect
            client.on_message = self.on_message
            client.connect_async(host.hostname or "localhost", host.port or (8883 if host.scheme == "mqtts" else 1883))
            self.client = client

    def start(self) -> None:
        if self.client:
            self.client.loop_start()

    def stop(self) -> None:
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()

    def on_connect(self, client, _data, _flags, reason, _props) -> None:
        self.connected = not reason.is_failure
        if self.connected:
            client.subscribe("ros/bridge")

    def on_disconnect(self, _client, _data, _flags, _reason, _props) -> None:
        self.connected = False
        with self.lock:
            self.latest_ros = {"running": False, "topics": []}

    def on_message(self, _client, _data, message) -> None:
        try:
            payload = json.loads(message.payload)
        except (UnicodeDecodeError, ValueError):
            return
        if isinstance(payload, dict):
            with self.lock:
                if payload.get("kind") == "status":
                    self.latest_ros = payload
                self.messages.append({"topic": message.topic, "payload": payload})

    def publish(self, topic: str, payload: dict, *, remember: bool = True) -> None:
        if remember:
            with self.lock:
                self.messages.append({"topic": topic, "payload": payload})
        if self.connected and self.client:
            self.client.publish(topic, json.dumps(payload, allow_nan=False))

    def snapshot(self) -> dict:
        with self.lock:
            return {"connected": self.connected, "messages": list(self.messages)}

    def ros_status(self) -> dict:
        with self.lock:
            return dict(self.latest_ros)
