from collections.abc import Iterable
from heapq import heappop, heappush

from .grid import EMPTY_CELLS, Cell, WarehouseGrid


class ReservationTable:
    """Index occupancy by cell and tick and detect opposing lane movements."""

    def __init__(self) -> None:
        self._cells: dict[tuple[Cell, int], str] = {}
        self._positions: dict[str, dict[int, Cell]] = {}

    def cell_free(self, cell: Cell, tick: int, owner: str | None = None) -> bool:
        occupant = self._cells.get((cell, tick))
        return occupant is None or occupant == owner

    def can_move(self, start: Cell, end: Cell, arrival_tick: int, owner: str | None = None) -> bool:
        if not self.cell_free(end, arrival_tick, owner):
            return False
        other = self._cells.get((start, arrival_tick))
        return other is None or other == owner or self._positions[other].get(arrival_tick - 1) != end

    def reserve(
        self, path: Iterable[Cell], start_tick: int = 0, *, owner: str, hold_until: int | None = None
    ) -> None:
        cells = tuple(path)
        if not cells or start_tick < 0:
            raise ValueError('A reservation needs a path and a nonnegative starting tick.')
        end_tick = start_tick + len(cells) - 1
        if hold_until is not None and hold_until > end_tick:
            cells += (cells[-1],) * (hold_until - end_tick)

        existing = self._positions.get(owner, {})
        previous = existing.get(start_tick - 1)
        for tick, cell in enumerate(cells, start_tick):
            if existing.get(tick, cell) != cell or not self.cell_free(cell, tick, owner):
                raise ValueError(f'Cell {cell} is already reserved at tick {tick}.')
            if previous is not None:
                self._check_step(previous, cell, tick, owner)
            previous = cell
        next_tick = start_tick + len(cells)
        if next_tick in existing:
            self._check_step(cells[-1], existing[next_tick], next_tick, owner)

        positions = self._positions.setdefault(owner, {})
        for tick, cell in enumerate(cells, start_tick):
            self._cells[(cell, tick)] = owner
            positions[tick] = cell

    def _check_step(self, start: Cell, end: Cell, tick: int, owner: str) -> None:
        if abs(start[0] - end[0]) + abs(start[1] - end[1]) > 1:
            raise ValueError(f'The step from {start} to {end} is not adjacent.')
        if not self.can_move(start, end, tick, owner):
            raise ValueError(f'The step from {start} to {end} conflicts at tick {tick}.')

    def release(self, owner: str, from_tick: int = 0) -> None:
        positions = self._positions.get(owner)
        if positions is None:
            return
        for tick in [tick for tick in positions if tick >= from_tick]:
            del self._cells[(positions.pop(tick), tick)]
        if not positions:
            del self._positions[owner]


def find_path(
    grid: WarehouseGrid,
    start: Cell,
    goal: Cell,
    *,
    blocked: Iterable[Cell] = EMPTY_CELLS,
    reservations: ReservationTable | None = None,
    start_tick: int = 0,
    horizon: int = 150,
    owner: str | None = None,
    goal_hold_until: int | None = None,
    allow_blocked_start: bool = False,
) -> tuple[Cell, ...] | None:
    """Return a time-expanded route, including the starting cell and any waits."""
    if start_tick < 0 or horizon < 0:
        raise ValueError('Start tick and horizon must be nonnegative.')
    blocked_cells = frozenset(blocked)
    distance = grid.distances_to(goal, blocked_cells)
    if start not in grid.walkable or goal not in distance:
        return None
    if reservations is not None and not reservations.cell_free(start, start_tick, owner):
        return None
    initial_distance = distance.get(start)
    if initial_distance is None and allow_blocked_start and start in blocked_cells:
        initial_distance = min((1 + distance[cell] for cell in grid.neighbors(start) if cell in distance), default=None)
    if initial_distance is None or initial_distance > horizon:
        return None

    initial = start, start_tick
    parents: dict[tuple[Cell, int], tuple[Cell, int] | None] = {initial: None}
    frontier = [(initial_distance, start_tick, start)]
    limit = start_tick + horizon
    while frontier:
        _, tick, cell = heappop(frontier)
        current = cell, tick
        if cell == goal and (
            reservations is None
            or goal_hold_until is None
            or all(reservations.cell_free(goal, future, owner) for future in range(tick + 1, goal_hold_until + 1))
        ):
            path = [cell]
            while (parent := parents[current]) is not None:
                current = parent
                path.append(current[0])
            return tuple(reversed(path))

        arrival_tick = tick + 1
        neighbors = grid.neighbors(cell, blocked_cells)
        if cell not in blocked_cells and reservations is not None:
            neighbors += (cell,)
        for neighbor in neighbors:
            state = neighbor, arrival_tick
            remaining = distance.get(neighbor)
            if state in parents or remaining is None or arrival_tick + remaining > limit:
                continue
            if reservations is not None and not reservations.can_move(cell, neighbor, arrival_tick, owner):
                continue
            parents[state] = current
            heappush(frontier, (arrival_tick - start_tick + remaining, arrival_tick, neighbor))
    return None
