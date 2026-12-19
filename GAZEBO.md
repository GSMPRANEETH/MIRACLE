# Gazebo warehouse setup

The 3D scene comes from Large Warehouse World. It includes warehouse racks, staging areas, loading docks, and parked delivery trucks. The upstream project documents the Apache 2.0 license and individual model licenses. [Pinned upstream scene](https://github.com/juanscelyg/large_warehouse_world/tree/a2816a80519114b6de978ea807e9ac700972c52c) [Zone and door coordinates](https://github.com/juanscelyg/large_warehouse_world/blob/a2816a80519114b6de978ea807e9ac700972c52c/config/large_warehouse_world_zones.yaml)

Install Git, Python 3, and Gazebo Harmonic. From the project directory, start the warehouse in Gazebo's viewer. [Gazebo Harmonic installation](https://gazebosim.org/docs/harmonic/install_ubuntu/)

```bash
python3 gazebo_warehouse.py
```

The launcher caches the pinned world, model assets, and configuration. It prepares a scene that can load from those assets by leaving out the decorative passenger cars that require separate Fuel downloads. The delivery trucks are part of the cached warehouse models. To prepare the files without starting the viewer or to run a short server check, use `--prepare` or `--headless --iterations 5`.

Use `warehouse.gazebo.json` for the project's Warehouse A waypoints. The coordinates are in meters in the upstream world frame. The file marks the warehouse-side handoff for `truck_box_a1`, the storage and staging approaches, a designated production handoff point, and a restricted crossing in the route graph. Verify the baseline and alternate lane connectivity with the same validator used for `warehouse.json`.

```bash
python3 warehouse.py warehouse.gazebo.json --block-lane LANE_NORTH_WEST
```
