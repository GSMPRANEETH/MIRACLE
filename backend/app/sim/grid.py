import json
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any


Cell = tuple[int, int]
EMPTY_CELLS: frozenset[Cell] = frozenset()
GRID_WIDTH = 40
GRID_HEIGHT = 25
PARKING_CELLS: tuple[Cell, ...] = ((10, 6), (13, 6), (24, 18), (11, 18), (24, 6), (26, 18))


@dataclass(frozen=True)
class Location:
    id: str
    name: str
    kind: str
    cell: Cell
    dock_id: str | None


@dataclass(frozen=True, eq=False)
class WarehouseGrid:
    width: int
    height: int
    waypoints: Mapping[str, Cell]
    locations: Mapping[str, Cell]
    location_specs: tuple[Location, ...]
    lanes: Mapping[str, tuple[Cell, ...]]
    open_lane_ids: frozenset[str]
    restricted_zones: Mapping[str, frozenset[Cell]]
    walkable: frozenset[Cell]
    parking_cells: tuple[Cell, ...]
    _adjacency: Mapping[Cell, tuple[Cell, ...]]

    @classmethod
    def from_file(cls, path: str | Path) -> "WarehouseGrid":
        with Path(path).open(encoding='utf-8') as source:
            return cls.from_map(json.load(source))

    @classmethod
    def from_map(
        cls, data: Mapping[str, Any], *, width: int = GRID_WIDTH, height: int = GRID_HEIGHT,
        parking_cells: tuple[Cell, ...] = PARKING_CELLS,
    ) -> "WarehouseGrid":
        if width < 1 or height < 1:
            raise ValueError('Grid dimensions must be positive.')
        waypoints = {
            waypoint['id']: grid_cell(waypoint['x_m'], waypoint['y_m'], width, height)
            for waypoint in data['waypoints']
        }
        locations = tuple(
            Location(
                entry['id'], entry['name'], entry['kind'], waypoints[entry['waypoint_id']], entry.get('dock_id')
            )
            for entry in data['locations']
        )
        zones = {}
        for zone in data['restricted_zones']:
            x1, y1 = grid_cell(zone['min_x_m'], zone['min_y_m'], width, height)
            x2, y2 = grid_cell(zone['max_x_m'], zone['max_y_m'], width, height)
            if x1 > x2 or y1 > y2:
                raise ValueError(f"Restricted zone {zone['id']} has invalid bounds.")
            zones[zone['id']] = frozenset((x, y) for x in range(x1, x2 + 1) for y in range(y1, y2 + 1))
        restricted = frozenset().union(*zones.values())

        lanes = {}
        open_lanes = set()
        adjacency = defaultdict(set)
        for lane in data['lanes']:
            lane_id = lane['id']
            cells = rasterize_lane(waypoints[lane['start']], waypoints[lane['end']])
            lanes[lane_id] = cells
            if not lane['is_open']:
                continue
            open_lanes.add(lane_id)
            for start, end in zip(cells, cells[1:]):
                if start in restricted or end in restricted:
                    continue
                adjacency[start].add(end)
                adjacency[end].add(start)

        corridor_cells = frozenset(adjacency)
        for index, cell in enumerate(parking_cells, 1):
            x, y = grid_cell(*cell, width, height)
            neighbors = corridor_cells.intersection(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
            if cell in adjacency or cell in restricted or len(neighbors) != 1:
                raise ValueError(f'Parking cell {cell} must connect to exactly one corridor cell.')
            waypoint_id = f'WP_PARKING_{index:02d}'
            if waypoint_id in waypoints:
                raise ValueError(f'Waypoint {waypoint_id} already exists.')
            neighbor = next(iter(neighbors))
            waypoints[waypoint_id] = cell
            adjacency[cell].add(neighbor)
            adjacency[neighbor].add(cell)

        walkable = frozenset(adjacency)
        for location in locations:
            if location.cell not in walkable:
                raise ValueError(f'Location {location.id} is outside the open lane network.')
        return cls(
            width=width,
            height=height,
            waypoints=MappingProxyType(waypoints),
            locations=MappingProxyType({location.id: location.cell for location in locations}),
            location_specs=locations,
            lanes=MappingProxyType(lanes),
            open_lane_ids=frozenset(open_lanes),
            restricted_zones=MappingProxyType(zones),
            walkable=walkable,
            parking_cells=parking_cells,
            _adjacency=MappingProxyType({cell: tuple(sorted(neighbors)) for cell, neighbors in adjacency.items()}),
        )

    def neighbors(self, cell: Cell, blocked: frozenset[Cell] = EMPTY_CELLS) -> tuple[Cell, ...]:
        return tuple(neighbor for neighbor in self._adjacency.get(cell, ()) if neighbor not in blocked)

    def lane_cells(self, lane_id: str, *, include_endpoints: bool = False) -> frozenset[Cell]:
        cells = self.lanes[lane_id]
        return frozenset(cells if include_endpoints else cells[1:-1])

    def distances_to(self, goal: Cell, blocked: Iterable[Cell] = EMPTY_CELLS) -> Mapping[Cell, int]:
        return self._distances_to(goal, frozenset(blocked) & self.walkable)

    @lru_cache(maxsize=128)
    def _distances_to(self, goal: Cell, blocked: frozenset[Cell]) -> Mapping[Cell, int]:
        if goal not in self.walkable or goal in blocked:
            return MappingProxyType({})
        distances = {goal: 0}
        queue = deque([goal])
        while queue:
            cell = queue.popleft()
            for neighbor in self.neighbors(cell, blocked):
                if neighbor not in distances:
                    distances[neighbor] = distances[cell] + 1
                    queue.append(neighbor)
        return MappingProxyType(distances)

    def shortest_distance(self, start: Cell, goal: Cell, blocked: Iterable[Cell] = EMPTY_CELLS) -> int | None:
        return self.distances_to(goal, blocked).get(start)


def grid_cell(x: int | float, y: int | float, width: int, height: int) -> Cell:
    if not (0 <= x < width and 0 <= y < height and int(x) == x and int(y) == y):
        raise ValueError(f'Coordinates ({x}, {y}) are outside the integer grid.')
    return int(x), int(y)


def rasterize_lane(start: Cell, end: Cell) -> tuple[Cell, ...]:
    dx, dy = end[0] - start[0], end[1] - start[1]
    if (dx == 0) == (dy == 0):
        raise ValueError(f'Lane from {start} to {end} must be a nonzero orthogonal segment.')
    length = abs(dx) + abs(dy)
    step_x, step_y = dx // length, dy // length
    return tuple((start[0] + step_x * index, start[1] + step_y * index) for index in range(length + 1))
