import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import ROOT, Settings
from .db import connect, initialize
from .models import SimClock, Vehicle, Zone
from .sim.grid import WarehouseGrid


LOCATION_CODES = {
    "DOCK_IN": "DOCK1",
    "DOCK_OUT": "DOCK2",
    "STORAGE_A": "A1",
    "STORAGE_B": "A2",
    "STORAGE_C": "A3",
    "STAGING_01": "B1",
    "PRODUCTION_01": "P1",
    "TRUCK_01": "TRUCK1",
}
CORRIDORS = {"A": "LANE_WEST_CONNECTOR", "B": "LANE_NORTH_WEST", "C": "LANE_EAST_CONNECTOR",
             "D": "LANE_SOUTH_EAST"}
DEMOS = [
    "Move 800 kg from A3 to Dock 2, urgent, avoid corridor C",
    "Move 450 kg from Dock 1 to A2, high priority",
    "Take 1200 kg from Truck 1 to A1",
    "Deliver 600 kg from A1 to P1 within 2 minutes",
    "Move 250 kg from B1 to Dock 2",
    "Transport 1100 kg from A2 to Dock 1, urgent",
    "Take 350 kg from Dock 1 to A3, avoid corridor A",
    "Move 900 kg from P1 to B1, high priority",
    "Deliver 1600 kg from A3 to Truck 1 within 3 minutes",
    "Move 180 kg from A2 to Dock 2",
]


def seed(session: Session, grid: WarehouseGrid) -> None:
    if session.get(SimClock, 1) is not None:
        return
    session.add(SimClock(id=1, tick=0, running=False))
    kinds = {"loading_dock": "dock", "delivery_truck": "truck"}
    for location in grid.location_specs:
        x, y = location.cell
        code = LOCATION_CODES.get(location.id, location.id)
        session.add(Zone(code=code, name=location.name, x=x, y=y,
                         kind=kinds.get(location.kind, location.kind),
                         omniverse_prim_path=f"/World/Zones/{code}"))

    for waypoint_id, (x, y) in grid.waypoints.items():
        if (x, y) not in grid.locations.values() and (x, y) not in grid.parking_cells:
            session.add(Zone(code=waypoint_id, name=waypoint_id.removeprefix("WP_").replace("_", " ").title(),
                             x=x, y=y, kind="aisle"))

    for code, cells in grid.restricted_zones.items():
        x, y = min(cells)
        session.add(Zone(code=code, name="Restricted center crossing", x=x, y=y, kind="restricted", blocked=True))

    for i, cell in enumerate(grid.parking_cells, start=1):
        session.add(Zone(code=f"CHARGE{i}", name=f"Charging bay {i}", x=cell[0], y=cell[1], kind="charging"))
    session.flush()
    parking = {zone.code: zone for zone in session.scalars(select(Zone).where(Zone.kind == "charging"))}
    bays = (1, 2, 6, 4, 5, 3)
    capacities = (500, 500, 1000, 1000, 2000, 2000)
    batteries = (76, 94, 87, 58, 79, 65)
    for i, (bay, capacity, battery) in enumerate(zip(bays, capacities, batteries, strict=True), start=1):
        zone = parking[f"CHARGE{bay}"]
        session.add(Vehicle(code=f"FLT-{i:02}", capacity_kg=capacity, battery_pct=battery, zone_id=zone.id,
                            ros_namespace=f"forklift_{i:02}", x=zone.x, y=zone.y))


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize the MIRACLE warehouse and fleet.")
    parser.parse_args()
    settings = Settings()
    sessions = connect(settings.active_database_url)
    initialize(sessions)
    grid = WarehouseGrid.from_file(ROOT / "warehouse.json")
    with sessions.begin() as session:
        seed(session, grid)
    print(f"Seeded a {grid.width} × {grid.height} warehouse with six forklifts.")


if __name__ == "__main__":
    main()
