"""Load and validate the static warehouse map and its bidirectional lanes."""

import argparse
import json
import math
from collections import deque
from collections.abc import Iterable
from pathlib import Path
from typing import Any


DEFAULT_MAP = Path(__file__).with_name("warehouse.json")
LOCATION_KINDS = {"loading_dock", "delivery_truck", "production", "staging", "storage"}


def load_map(path: str | Path = DEFAULT_MAP) -> dict[str, Any]:
    """Read a version 1 map and check that its transport locations are connected."""
    map_data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_map(map_data)
    return map_data


def validate_map(map_data: object) -> None:
    """Raise ValueError for malformed geometry, references, or disconnected locations."""
    if not isinstance(map_data, dict) or type(map_data.get("schema_version")) is not int:
        raise ValueError("Map must be an object with an integer schema_version")
    if map_data["schema_version"] != 1:
        raise ValueError("Unsupported warehouse schema version")
    warehouse_id = _required_text(map_data, "warehouse_id", "Map")
    width = _number(map_data, "width_m", warehouse_id)
    height = _number(map_data, "height_m", warehouse_id)
    if width <= 0 or height <= 0:
        raise ValueError("Warehouse dimensions must be positive")

    seen_ids = {warehouse_id}
    waypoints = _index_records(map_data, "waypoints", seen_ids)
    locations = _index_records(map_data, "locations", seen_ids)
    lanes = _index_records(map_data, "lanes", seen_ids)
    zones = _index_records(map_data, "restricted_zones", seen_ids)

    points = {}
    for waypoint_id, waypoint in waypoints.items():
        x = _number(waypoint, "x_m", waypoint_id)
        y = _number(waypoint, "y_m", waypoint_id)
        if not (0 <= x <= width and 0 <= y <= height):
            raise ValueError(f"Waypoint {waypoint_id} is outside the warehouse bounds")
        points[waypoint_id] = (x, y)

    rectangles = {}
    for zone_id, zone in zones.items():
        min_x = _number(zone, "min_x_m", zone_id)
        min_y = _number(zone, "min_y_m", zone_id)
        max_x = _number(zone, "max_x_m", zone_id)
        max_y = _number(zone, "max_y_m", zone_id)
        if not (0 <= min_x < max_x <= width and 0 <= min_y < max_y <= height):
            raise ValueError(f"Restricted zone {zone_id} has invalid bounds")
        rectangles[zone_id] = (min_x, min_y, max_x, max_y)

    open_connections = set()
    for lane_id, lane in lanes.items():
        start = _required_text(lane, "start", lane_id)
        end = _required_text(lane, "end", lane_id)
        if start not in points or end not in points:
            raise ValueError(f"Lane {lane_id} has an unknown endpoint")
        if points[start] == points[end]:
            raise ValueError(f"Lane {lane_id} must connect distinct positions")
        if not isinstance(lane.get("is_open"), bool):
            raise ValueError(f"Lane {lane_id} must have a boolean is_open")
        if lane["is_open"]:
            for zone_id, rectangle in rectangles.items():
                if _intersects_rectangle(points[start], points[end], rectangle):
                    raise ValueError(f"Open lane {lane_id} intersects restricted zone {zone_id}")
            open_connections.add(frozenset((start, end)))

    if not locations:
        raise ValueError("Warehouse must have at least one transport location")
    for location_id, location in locations.items():
        _required_text(location, "name", location_id)
        if _required_text(location, "kind", location_id) not in LOCATION_KINDS:
            raise ValueError(f"Location {location_id} has an unknown kind")
        waypoint_id = _required_text(location, "waypoint_id", location_id)
        if waypoint_id not in points:
            raise ValueError(f"Location {location_id} has an unknown waypoint")

    for location_id, location in locations.items():
        if location["kind"] == "delivery_truck":
            dock_id = _required_text(location, "dock_id", location_id)
            dock = locations.get(dock_id)
            if dock is None or dock["kind"] != "loading_dock":
                raise ValueError(f"Delivery truck {location_id} must reference a loading dock")
            connection = frozenset((location["waypoint_id"], dock["waypoint_id"]))
            if connection not in open_connections:
                raise ValueError(f"Delivery truck {location_id} needs an open lane to {dock_id}")

    check_connectivity(map_data)


def reachable_waypoints(
    map_data: dict[str, Any], start: str, *, blocked_lanes: Iterable[str] = ()
) -> set[str]:
    """Return the waypoints reachable on a validated map with temporary lane closures."""
    neighbors: dict[str, list[str]] = {waypoint["id"]: [] for waypoint in map_data["waypoints"]}
    if start not in neighbors:
        raise ValueError(f"Unknown starting waypoint {start}")
    blocked = set(blocked_lanes)
    unknown = blocked.difference(lane["id"] for lane in map_data["lanes"])
    if unknown:
        raise ValueError(f"Unknown blocked lanes: {', '.join(sorted(unknown))}")
    for lane in map_data["lanes"]:
        if lane["is_open"] and lane["id"] not in blocked:
            neighbors[lane["start"]].append(lane["end"])
            neighbors[lane["end"]].append(lane["start"])

    reached = {start}
    pending = deque([start])
    while pending:
        for neighbor in neighbors[pending.popleft()]:
            if neighbor not in reached:
                reached.add(neighbor)
                pending.append(neighbor)
    return reached


def check_connectivity(map_data: dict[str, Any], *, blocked_lanes: Iterable[str] = ()) -> None:
    """Raise ValueError if any transport location is cut off from the others."""
    locations = map_data["locations"]
    origin = locations[0]
    reached = reachable_waypoints(map_data, origin["waypoint_id"], blocked_lanes=blocked_lanes)
    unreachable = [location["id"] for location in locations if location["waypoint_id"] not in reached]
    if unreachable:
        raise ValueError(f"Locations unreachable from {origin['id']}: {', '.join(unreachable)}")


def _index_records(
    map_data: dict[str, Any], key: str, seen_ids: set[str]
) -> dict[str, dict[str, Any]]:
    records = map_data.get(key)
    if not isinstance(records, list):
        raise ValueError(f"Map must contain a {key} array")
    indexed = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(f"Each entry in {key} must be an object")
        record_id = _required_text(record, "id", f"Record in {key}")
        if record_id in seen_ids:
            raise ValueError(f"Duplicate ID {record_id}")
        seen_ids.add(record_id)
        indexed[record_id] = record
    return indexed


def _required_text(record: dict[str, Any], key: str, label: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must have a nonempty {key}")
    return value


def _number(record: dict[str, Any], key: str, label: str) -> float:
    value = record.get(key)
    if type(value) not in (int, float):
        raise ValueError(f"{label} must have a finite {key}")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError(f"{label} must have a finite {key}") from error
    if not math.isfinite(number):
        raise ValueError(f"{label} must have a finite {key}")
    return number


def _intersects_rectangle(
    start: tuple[float, float], end: tuple[float, float], rectangle: tuple[float, float, float, float]
) -> bool:
    """Clip a lane segment against a rectangle, including its boundary."""
    entry, exit = 0.0, 1.0
    for origin, target, lower, upper in zip(start, end, rectangle[:2], rectangle[2:]):
        delta = target - origin
        if delta == 0:
            if not lower <= origin <= upper:
                return False
            continue
        first, last = sorted(((lower - origin) / delta, (upper - origin) / delta))
        entry = max(entry, first)
        exit = min(exit, last)
        if entry > exit:
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", nargs="?", type=Path, default=DEFAULT_MAP)
    parser.add_argument(
        "--block-lane", action="append", default=[], metavar="ID",
        help="check transport connectivity with this lane temporarily closed",
    )
    args = parser.parse_args()
    try:
        map_data = load_map(args.map)
        if args.block_lane:
            check_connectivity(map_data, blocked_lanes=args.block_lane)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Warehouse check failed: {error}\n")

    location_count = len(map_data["locations"])
    print(f"{map_data['warehouse_id']} is valid. All {location_count} transport locations are reachable.")
    if args.block_lane:
        print(f"Temporary closures checked: {', '.join(args.block_lane)}")


if __name__ == "__main__":
    main()
