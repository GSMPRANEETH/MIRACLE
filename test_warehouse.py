import unittest

from warehouse import DEFAULT_MAP, check_connectivity, load_map, reachable_waypoints, validate_map


class WarehouseMapTest(unittest.TestCase):
    def setUp(self):
        self.warehouse = load_map()

    def test_seed_contains_the_required_transport_locations(self):
        locations = {location["id"]: location for location in self.warehouse["locations"]}
        self.assertEqual(locations["DOCK_IN"]["kind"], "loading_dock")
        self.assertEqual(locations["DOCK_OUT"]["kind"], "loading_dock")
        self.assertEqual(locations["TRUCK_01"]["dock_id"], "DOCK_OUT")
        self.assertEqual(locations["PRODUCTION_01"]["kind"], "production")
        self.assertEqual(locations["STAGING_01"]["kind"], "staging")
        storage_ids = {entry["id"] for entry in locations.values() if entry["kind"] == "storage"}
        self.assertEqual(storage_ids, {"STORAGE_A", "STORAGE_B", "STORAGE_C"})
        check_connectivity(self.warehouse)

    def test_storage_b_is_reachable_after_the_direct_lane_closes(self):
        detour = ("LANE_NORTH_WEST",)
        cut_off = (*detour, "LANE_EAST_CONNECTOR")
        gazebo_map = load_map(DEFAULT_MAP.with_name("warehouse.gazebo.json"))
        for warehouse in (self.warehouse, gazebo_map):
            with self.subTest(warehouse=warehouse["warehouse_id"]):
                check_connectivity(warehouse, blocked_lanes=detour)
                reached = reachable_waypoints(warehouse, "WP_RECEIVING", blocked_lanes=detour)
                self.assertIn("WP_STORAGE_B", reached)
                with self.assertRaisesRegex(ValueError, r"unreachable.*STORAGE_B"):
                    check_connectivity(warehouse, blocked_lanes=cut_off)

    def test_rejects_duplicate_ids(self):
        self.warehouse["waypoints"].append(self.warehouse["waypoints"][0].copy())
        with self.assertRaisesRegex(ValueError, "Duplicate ID WP_WEST_SOUTH"):
            validate_map(self.warehouse)

    def test_rejects_a_lane_with_an_unknown_endpoint(self):
        self.warehouse["lanes"][0]["end"] = "WP_MISSING"
        with self.assertRaisesRegex(ValueError, "Lane LANE_SOUTH_WEST has an unknown endpoint"):
            validate_map(self.warehouse)

    def test_rejects_out_of_bounds_transport_locations(self):
        receiving = next(
            waypoint for waypoint in self.warehouse["waypoints"] if waypoint["id"] == "WP_RECEIVING"
        )
        receiving["x_m"] = -1
        with self.assertRaisesRegex(ValueError, "Waypoint WP_RECEIVING is outside the warehouse bounds"):
            validate_map(self.warehouse)

    def test_rejects_open_lanes_through_restricted_zones(self):
        center = next(
            lane for lane in self.warehouse["lanes"] if lane["id"] == "LANE_CENTER_CONNECTOR"
        )
        center["is_open"] = True
        with self.assertRaisesRegex(ValueError, "LANE_CENTER_CONNECTOR intersects restricted zone ZONE_CENTER"):
            validate_map(self.warehouse)


if __name__ == "__main__":
    unittest.main()
