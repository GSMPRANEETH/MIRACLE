import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class ApiTest(unittest.TestCase):
    """Every arch.md §6 endpoint answers with its documented shape, including the frozen WS contract."""

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        settings = Settings(demo_mode=True, database_url=f"sqlite:///{Path(cls.directory.name) / 'fleet.db'}")
        cls.context = TestClient(create_app(settings))
        cls.client = cls.context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.context.__exit__(None, None, None)
        cls.directory.cleanup()

    def test_health_and_demo(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        self.assertEqual(len(self.client.get("/demo").json()["examples"]), 10)

    def test_chat_contract_and_errors(self):
        response = self.client.post("/chat", json={"text": "Move 250 kg from B1 to Dock 2"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"task", "allocation", "plan", "warnings"})
        self.assertEqual(set(body["allocation"]) >= {"vehicle_code", "capacity_kg", "battery_pct", "distance_m",
                                                     "reason"}, True)
        self.assertEqual(self.client.post("/chat", json={"text": "Move 1 kg from Mars to A1"}).status_code, 422)
        self.assertEqual(self.client.post("/chat", json={"text": ""}).status_code, 422)
        overweight = self.client.post("/chat", json={"text": "Move 5000 kg from A1 to A2"}).json()
        self.assertIsNone(overweight["allocation"])
        self.assertTrue(overweight["warnings"])

    def test_tasks_and_cancellation(self):
        task = self.client.post("/tasks", json={"text": "Move 180 kg from A2 to Dock 2"}).json()["task"]
        self.assertIn(task["id"], [row["id"] for row in self.client.get("/tasks").json()])
        cancelled = self.client.patch(f"/tasks/{task['id']}", json={"status": "cancelled"}).json()
        self.assertEqual(cancelled["status"], "failed")
        self.assertEqual(self.client.patch("/tasks/9999", json={"status": "cancelled"}).status_code, 404)

    def test_vehicle_registration_and_status(self):
        created = self.client.post("/vehicles", json={"code": "FLT-07", "capacity_kg": 750, "battery_pct": 40})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.client.post("/vehicles", json={"code": "FLT-07", "capacity_kg": 750}).status_code, 409)
        vehicle_id = created.json()["id"]
        self.assertEqual(self.client.patch(f"/vehicles/{vehicle_id}", json={"status": "charging"}).json()["status"],
                         "charging")
        self.assertIn("FLT-07", [row["code"] for row in self.client.get("/vehicles").json()])

    def test_sim_block_analytics_and_ws_contract(self):
        self.assertTrue(self.client.post("/sim/start").json()["running"])
        corridor = self.client.get("/sim").json()["corridor_cells"]["B"]
        blocked = self.client.post("/sim/block", json={"cells": corridor[:2]}).json()
        self.assertTrue({tuple(cell) for cell in corridor[:2]} <= {tuple(cell) for cell in blocked["blocked_cells"]})
        self.client.post("/sim/block", json={"cells": corridor[:2], "blocked": False})
        self.assertEqual(self.client.post("/sim/block", json={"cells": [[0, 0]]}).status_code, 422)
        self.assertTrue({"naive_dist", "optimized_dist", "savings_pct", "utilization", "solver"}
                        <= set(self.client.get("/analytics").json()))
        with self.client.websocket_connect("/ws/sim") as socket:
            frame = socket.receive_json()
        self.assertTrue({"t", "vehicles", "events"} <= set(frame))
        self.assertEqual(frame["renderer"], "canvas")
        for vehicle in frame["vehicles"]:
            self.assertTrue({"id", "x", "y", "z", "path", "status", "task_id"} <= set(vehicle))
        with self.client.websocket_connect("/ws/mqtt") as socket:
            self.assertIsInstance(socket.receive_json(), dict)

    def test_cv_ml_and_ros_endpoints(self):
        detection = self.client.post("/cv/detect", json={"camera_id": "cam-1"}).json()
        self.assertTrue(detection["detections"])
        self.assertEqual(self.client.post("/cv/detect", json={"camera_id": "nope"}).status_code, 404)
        with self.client.stream("GET", "/cv/feed/cam-1") as feed:
            self.assertTrue(feed.headers["content-type"].startswith("multipart/x-mixed-replace"))
            self.assertIn(b"\xff\xd8", next(feed.iter_bytes()))
        self.assertTrue(self.client.get("/ml/forecast").json()["forecasts"])
        anomaly = self.client.post("/ml/anomalies", json={"vehicle_id": 1, "speed_mps": 0.1, "deviation_m": 9,
                                                          "idle_seconds": 300}).json()
        self.assertTrue(anomaly["is_anomaly"])
        self.assertTrue(self.client.get("/ml/anomalies").json()["anomalies"])
        self.assertTrue(self.client.get("/ros/topics").json()["topics"])
        self.assertEqual(self.client.post("/ros/bridge/start").status_code, 503)


class AuthTest(unittest.TestCase):
    def test_api_key_is_required_when_configured(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(demo_mode=True, api_key="secret",
                                database_url=f"sqlite:///{Path(directory) / 'fleet.db'}")
            with TestClient(create_app(settings)) as client:
                self.assertEqual(client.get("/tasks").status_code, 401)
                self.assertEqual(client.get("/tasks", headers={"X-API-Key": "secret"}).status_code, 200)
                self.assertEqual(client.get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
