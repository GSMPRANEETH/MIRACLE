from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[2]
TICK_SECONDS = 0.25


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT / 'fleet.db'}"
    solver: Literal["ortools", "cuopt"] = "ortools"
    sim: Literal["canvas", "omniverse"] = "canvas"
    demo_mode: bool = False
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"
    api_key: str = ""
    mqtt_broker: str = ""

    @property
    def active_database_url(self) -> str:
        if self.demo_mode and not self.database_url.startswith("sqlite:"):
            return f"sqlite:///{ROOT / 'fleet.db'}"
        return self.database_url

    @property
    def active_solver(self) -> str:
        return "ortools" if self.demo_mode else self.solver

    @property
    def active_sim(self) -> str:
        return "canvas" if self.demo_mode else self.sim
