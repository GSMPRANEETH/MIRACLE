"""Omniverse Kit SDK bridge (SIM=omniverse): arch.md §8.

Builds a USD stage for the warehouse (one prim per zone at `Zone.omniverse_prim_path`, one per forklift
under /World/Forklifts) and updates forklift transforms kinematically every tick through `omni.usd` and
`omni.kit.commands`; there is no physics. It needs a running Kit app. Outside Kit the bridge reports
itself unavailable and the engine keeps rendering with the Canvas fallback, so 2D parity is guaranteed.
"""
import importlib
import logging
from typing import Any

from .canvas_renderer import CanvasRenderer


logger = logging.getLogger(__name__)
CELL_M = 1.0  # one grid cell is one metre on the warehouse floor
FORKLIFT_ROOT = "/World/Forklifts"


def forklift_prim(code: str) -> str:
    return f"{FORKLIFT_ROOT}/{code.replace('-', '_')}"


class OmniverseBridge:
    name = "omniverse"

    def __init__(self, modules: dict[str, Any] | None = None):
        self.canvas = CanvasRenderer()
        self.created: set[str] = set()
        self.error = ""
        try:
            self.usd = modules["omni.usd"] if modules else importlib.import_module("omni.usd")
            self.commands = modules["omni.kit.commands"] if modules else importlib.import_module("omni.kit.commands")
            self.gf = modules["pxr.Gf"] if modules else importlib.import_module("pxr.Gf")
            self.available = True
        except (ImportError, KeyError) as error:
            self.available = False
            self.error = f"Omniverse Kit SDK is not available ({error}). Rendering with Canvas."
            logger.warning(self.error)

    def stage(self):
        return self.usd.get_context().get_stage()

    def ensure_prim(self, path: str, prim_type: str = "Xform") -> None:
        if path in self.created:
            return
        stage = self.stage()
        if not stage.GetPrimAtPath(path).IsValid():
            self.commands.execute("CreatePrim", prim_path=path, prim_type=prim_type)
        self.created.add(path)

    def place(self, path: str, x: float, y: float, z: float) -> None:
        # Grid y runs along the warehouse floor; USD is Y-up, so floor coordinates map to (x, z).
        self.commands.execute("TransformPrimSRT", path=path,
                              new_translation=self.gf.Vec3d(x * CELL_M, z * CELL_M, y * CELL_M))

    def render(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        frame = self.canvas.render(snapshot)
        if not self.available:
            return {**frame, "renderer": "canvas", "omniverse_error": self.error}
        try:
            for zone in snapshot.get("zones", []):
                path = zone.get("omniverse_prim_path") or f"/World/Zones/{zone['code']}"
                if path not in self.created:
                    self.ensure_prim(path)
                    self.place(path, zone["x"], zone["y"], zone.get("z", 0))
            for vehicle in snapshot["vehicles"]:
                path = forklift_prim(vehicle.get("code") or str(vehicle["id"]))
                self.ensure_prim(path)
                self.place(path, vehicle["x"], vehicle["y"], vehicle.get("z", 0))
        except Exception as error:  # Kit raises its own types; never let 3D stop the simulation.
            self.error = f"Omniverse update failed ({type(error).__name__}). Rendering with Canvas."
            logger.exception("Omniverse update failed")
            return {**frame, "renderer": "canvas", "omniverse_error": self.error}
        return {**frame, "renderer": self.name}

    def close(self) -> None:
        self.created.clear()


def make_renderer(sim: str):
    return OmniverseBridge() if sim == "omniverse" else CanvasRenderer()
