import unittest
from pathlib import Path
from unittest.mock import patch

from app.optimization import Delivery, FleetVehicle, optimize
from app.sim.grid import WarehouseGrid


WAREHOUSE = Path(__file__).resolve().parents[2] / "warehouse.json"


class OptimizationTest(unittest.TestCase):
    def setUp(self):
        self.grid = WarehouseGrid.from_file(WAREHOUSE)
        self.dock = self.grid.locations["DOCK_IN"]
        self.a = self.grid.locations["STORAGE_A"]
        self.b = self.grid.locations["STORAGE_B"]
        self.c = self.grid.locations["STORAGE_C"]
        self.light = FleetVehicle(1, "FLT-01", self.dock, 500, 95)
        self.heavy = FleetVehicle(2, "FLT-02", self.grid.parking_cells[1], 1000, 80)

    def test_capacity_is_enforced_per_load_across_sequential_deliveries(self):
        tasks = [Delivery(1, self.dock, self.b, 800), Delivery(2, self.b, self.dock, 800),
                 Delivery(3, self.a, self.c, 1500)]
        result = optimize(self.grid, [self.light, self.heavy], tasks)

        self.assertEqual(result.routes, {1: [], 2: [1, 2]})
        self.assertEqual(result.total_dist, 69)
        self.assertEqual(result.baseline_dist, 69)
        self.assertTrue(any("Task 3" in warning for warning in result.warnings))

    def test_prioritizes_urgent_deadline_when_both_jobs_cannot_fit(self):
        normal = Delivery(1, self.dock, self.b, 400, deadline_ticks=29)
        urgent = Delivery(2, self.dock, self.a, 400, priority="urgent", deadline_ticks=20)
        result = optimize(self.grid, [self.light], [normal, urgent])

        self.assertEqual(result.routes, {1: [2]})
        self.assertEqual(result.total_dist, 19)
        self.assertEqual(result.baseline_dist, 19)
        self.assertTrue(any("Task 1" in warning for warning in result.warnings))

    def test_same_work_fifo_has_no_comparable_distance_if_it_misses_a_deadline(self):
        first = Delivery(1, self.dock, self.b, 400)
        second = Delivery(2, self.dock, self.a, 400, deadline_ticks=20)
        result = optimize(self.grid, [self.light], [first, second])

        self.assertEqual(result.routes, {1: [2, 1]})
        self.assertIsNone(result.baseline_dist)

    def test_reorders_the_same_deliveries_to_reduce_total_distance(self):
        tasks = [Delivery(1, self.dock, self.b, 400), Delivery(2, self.c, self.dock, 400),
                 Delivery(3, self.b, self.c, 400)]
        result = optimize(self.grid, [self.light], tasks)

        self.assertEqual(result.routes, {1: [1, 3, 2]})
        self.assertLess(result.total_dist, result.baseline_dist)

    def test_uses_a_detour_for_job_specific_restrictions(self):
        northwest = self.grid.lane_cells("LANE_NORTH_WEST")
        east = self.grid.lane_cells("LANE_EAST_CONNECTOR")
        job = Delivery(1, self.dock, self.b, 400, avoid_cells=northwest)
        detour = optimize(self.grid, [self.light], [job])
        self.assertEqual(detour.total_dist, 49)
        disconnected = optimize(self.grid, [self.light], [job], blocked=east)
        self.assertEqual(disconnected.routes, {1: []})
        self.assertTrue(disconnected.warnings)

    def test_cuda_error_falls_back_to_real_cpu_solver(self):
        job = Delivery(1, self.dock, self.a, 400)
        with patch("app.optimization._solve_cuopt", side_effect=RuntimeError("No CUDA device")) as adapter:
            result = optimize(self.grid, [self.light], [job], solver="cuopt")

        adapter.assert_called_once()
        self.assertEqual(result.solver, "ortools")
        self.assertEqual(result.routes, {1: [1]})
        self.assertTrue(any("cuOpt is unavailable" in warning for warning in result.warnings))
