import unittest
from pathlib import Path

from app.sim.astar import ReservationTable, find_path
from app.sim.grid import PARKING_CELLS, WarehouseGrid


WAREHOUSE = Path(__file__).resolve().parents[2] / "warehouse.json"


def crossing() -> WarehouseGrid:
    return WarehouseGrid.from_map(
        {
            "waypoints": [
                {"id": name, "x_m": x, "y_m": y}
                for name, x, y in (("left", 0, 1), ("right", 4, 1), ("south", 2, 0), ("north", 2, 2))
            ],
            "lanes": [
                {"id": "horizontal", "start": "left", "end": "right", "is_open": True},
                {"id": "vertical", "start": "south", "end": "north", "is_open": True},
            ],
            "locations": [],
            "restricted_zones": [],
        },
        width=5,
        height=3,
        parking_cells=(),
    )


class GridTests(unittest.TestCase):
    def test_seed_map_preserves_transport_points_and_spur_parking(self):
        grid = WarehouseGrid.from_file(WAREHOUSE)
        self.assertEqual((grid.width, grid.height), (40, 25))
        self.assertTrue({"DOCK_IN", "DOCK_OUT", "TRUCK_01", "STORAGE_C"} <= grid.locations.keys())
        self.assertFalse(grid.walkable & grid.restricted_zones["ZONE_CENTER"])
        self.assertEqual(grid.parking_cells, PARKING_CELLS)
        for cell in grid.parking_cells:
            self.assertIn(cell, grid.walkable)
            self.assertEqual(len(grid.neighbors(cell)), 1)

    def test_corridor_closure_uses_existing_east_detour(self):
        grid = WarehouseGrid.from_file(WAREHOUSE)
        pickup = grid.locations["DOCK_IN"]
        dropoff = grid.locations["STORAGE_B"]
        self.assertEqual(grid.shortest_distance(pickup, dropoff), 29)
        blocked = grid.lane_cells("LANE_NORTH_WEST")
        path = find_path(grid, pickup, dropoff, blocked=blocked)
        self.assertIsNotNone(path)
        self.assertEqual(len(path) - 1, 49)
        self.assertFalse(blocked.intersection(path))
        self.assertIsNone(find_path(grid, pickup, dropoff, blocked=blocked | grid.lane_cells("LANE_EAST_CONNECTOR")))


class ReservationTests(unittest.TestCase):
    def test_crossing_waits_and_never_shares_occupied_cell(self):
        grid = crossing()
        reservations = ReservationTable()
        horizontal = find_path(grid, (0, 1), (4, 1))
        reservations.reserve(horizontal, owner="one")

        vertical = find_path(grid, (2, 0), (2, 2), reservations=reservations, start_tick=1)
        self.assertEqual(vertical, ((2, 0), (2, 0), (2, 1), (2, 2)))
        reservations.reserve(vertical, 1, owner="two")
        for tick, cell in enumerate(vertical, 1):
            self.assertFalse(reservations.cell_free(cell, tick, "one"))

    def test_head_on_swap_is_rejected_and_failed_reservation_is_atomic(self):
        grid = crossing()
        reservations = ReservationTable()
        reservations.reserve(((1, 1), (2, 1)), owner="one")
        self.assertIsNone(find_path(grid, (2, 1), (1, 1), reservations=reservations, horizon=1))
        with self.assertRaisesRegex(ValueError, "conflicts"):
            reservations.reserve(((2, 1), (1, 1)), owner="two")
        self.assertTrue(reservations.cell_free((2, 1), 0))
        reservations.release("one", from_tick=1)
        self.assertFalse(reservations.cell_free((1, 1), 0))
        self.assertEqual(
            find_path(grid, (2, 1), (1, 1), reservations=reservations, horizon=1), ((2, 1), (1, 1))
        )

    def test_destination_hold_delays_arrival_until_remaining_ticks_are_free(self):
        reservations = ReservationTable()
        reservations.reserve(((2, 2),), 4, owner="other")
        path = find_path(crossing(), (2, 0), (2, 2), reservations=reservations, goal_hold_until=5)
        self.assertIsNotNone(path)
        self.assertEqual(len(path) - 1, 5)
        self.assertNotEqual(path[4], (2, 2))
        reservations.reserve(path, owner="forklift", hold_until=7)
        self.assertFalse(reservations.cell_free((2, 2), 7))

    def test_existing_position_can_leave_a_newly_blocked_cell(self):
        center = (2, 1)
        self.assertIsNone(find_path(crossing(), center, (2, 2), blocked={center}))
        self.assertEqual(
            find_path(crossing(), center, (2, 2), blocked={center}, allow_blocked_start=True),
            (center, (2, 2)),
        )
