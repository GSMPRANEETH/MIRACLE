"""Shared fixture: a seeded engine on a throwaway SQLite database in offline demo mode."""
import asyncio
import tempfile
import unittest
from pathlib import Path

from app.config import ROOT, Settings
from app.db import connect, initialize
from app.nemo_agents.parse_agent import parse_request
from app.seed import seed
from app.sim.engine import FleetEngine
from app.sim.grid import WarehouseGrid


GRID = WarehouseGrid.from_file(ROOT / "warehouse.json")


class FleetCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.settings = Settings(demo_mode=True, database_url=f"sqlite:///{Path(self.directory.name) / 'fleet.db'}")
        self.sessions = connect(self.settings.active_database_url)
        initialize(self.sessions)
        with self.sessions.begin() as session:
            seed(session, GRID)
        self.engine = FleetEngine(self.settings, self.sessions, GRID)

    def tearDown(self):
        self.sessions.kw["bind"].dispose()
        self.directory.cleanup()

    def chat(self, text: str) -> dict:
        draft, _ = asyncio.run(parse_request(text, "", self.settings))
        task_id, _ = self.engine.enqueue(text, self.engine.validate(draft))
        self.engine.allocate(task_id)
        result = self.engine.replan("new_task")
        self.engine.set_running()
        return result

    def advance(self, ticks: int) -> list[str]:
        reasons = []
        for _ in range(ticks):
            if reason := self.engine.tick():
                reasons.append(reason)
                self.engine.replan(reason)
        return reasons
