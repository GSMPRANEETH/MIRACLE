from collections import defaultdict
from datetime import timedelta
from threading import RLock
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..config import TICK_SECONDS, Settings
from ..nemo_agents.allocate_agent import Allocation, Candidate, score_vehicles
from ..models import BlockedCell, Event, RoutePlan, SimClock, Task, Vehicle, Zone, utcnow
from ..optimization import Delivery, FleetVehicle, optimize
from ..schemas import DomainError, TaskDraft, TaskPatch, VehicleCreate, VehiclePatch
from ..seed import CORRIDORS, LOCATION_CODES
from .astar import ReservationTable, find_path
from .grid import Cell, WarehouseGrid
from .omniverse_bridge import make_renderer


HORIZON = 480
RETRY_TICKS = 8
PRIORITIES = {"urgent": 0, "high": 1, "normal": 2}


def vehicle_cell(vehicle: Vehicle) -> Cell:
    return vehicle.x, vehicle.y


def zone_cell(zone: Zone) -> Cell:
    return zone.x, zone.y


def vehicle_info(vehicle: Vehicle, task: Task | None = None, tick: int = 0) -> dict[str, Any]:
    return {
        "id": vehicle.id, "code": vehicle.code, "x": vehicle.x, "y": vehicle.y, "z": vehicle.z,
        "capacity_kg": vehicle.capacity_kg, "battery_pct": vehicle.battery_pct, "status": vehicle.status,
        "zone_id": vehicle.zone_id, "ros_namespace": vehicle.ros_namespace, "max_speed_mps": vehicle.max_speed_mps,
        "task_id": task.id if task else None,
        "path": [{"x": x, "y": y, "z": 0, "t": tick + offset}
                 for offset, (x, y) in enumerate(vehicle.path, start=1)],
    }


def task_info(task: Task, zones: dict[int, Zone]) -> dict[str, Any]:
    return {
        "id": task.id, "raw_text": task.raw_text, "weight_kg": task.weight_kg,
        "kind": "reposition" if task.weight_kg == 0 else "delivery",
        "pickup_zone_id": task.pickup_zone_id, "dropoff_zone_id": task.dropoff_zone_id,
        "pickup": zones[task.pickup_zone_id].code, "dropoff": zones[task.dropoff_zone_id].code,
        "priority": task.priority, "deadline_min": task.deadline_min, "avoid_zones": task.avoid_zones,
        "status": task.status, "vehicle_id": task.vehicle_id, "created_at": task.created_at.isoformat(),
        "forecast_demand_score": task.forecast_demand_score,
    }


def event_info(event: Event) -> dict[str, Any]:
    return {"id": event.id, "kind": event.kind, "payload": event.payload, "ts": event.ts.isoformat()}


def record(session: Session, kind: str, **payload: Any) -> None:
    session.add(Event(kind=kind, payload=payload))


def locked_clock(session: Session) -> SimClock:
    return session.scalars(select(SimClock).where(SimClock.id == 1).with_for_update()).one()


def blocked_cells(session: Session) -> frozenset[Cell]:
    return frozenset((row.x, row.y) for row in session.scalars(select(BlockedCell)))


class FleetEngine:
    def __init__(self, settings: Settings, sessions: sessionmaker[Session], grid: WarehouseGrid):
        self.settings = settings
        self.sessions = sessions
        self.grid = grid
        self.lock = RLock()
        self.corridors = {code: grid.lane_cells(lane_id) for code, lane_id in CORRIDORS.items()}
        self.restricted = frozenset().union(*grid.restricted_zones.values())
        # Set when a replan held work because another forklift occupied its path. The tick loop
        # retries until the path clears. Starts set so a restart replans persisted work.
        self.retry_pending = True
        self.moved = True
        self.renderer = make_renderer(settings.active_sim)

    def catalog(self) -> dict[str, str]:
        with self.sessions() as session:
            zones = list(session.scalars(select(Zone)))
        aliases = {}
        for zone in zones:
            for name in (zone.name, zone.code):
                aliases[normalize(name)] = zone.code
        for original, code in LOCATION_CODES.items():
            aliases[normalize(original)] = code
        aliases.update({"receiving": "DOCK1", "outbound": "DOCK2", "production": "P1", "staging": "B1"})
        for code in self.corridors:
            aliases[normalize(f"corridor {code}")] = f"CORRIDOR_{code}"
            aliases[normalize(f"CORRIDOR_{code}")] = f"CORRIDOR_{code}"
            aliases[normalize(code)] = f"CORRIDOR_{code}"
        return aliases

    def validate(self, draft: TaskDraft) -> TaskDraft:
        aliases = self.catalog()

        def resolve(raw: str) -> str:
            if (code := aliases.get(normalize(raw))) is None:
                raise DomainError(f"Unknown warehouse location or corridor '{raw}'.")
            return code

        pickup, dropoff = resolve(draft.pickup), resolve(draft.dropoff)
        if pickup == dropoff or pickup.startswith("CORRIDOR_") or dropoff.startswith("CORRIDOR_"):
            raise DomainError("Choose different pickup and destination zones.")
        avoided = list(dict.fromkeys(resolve(zone) for zone in draft.avoid_zones))
        if pickup in avoided or dropoff in avoided:
            raise DomainError("The pickup and destination must be outside the avoided zones.")
        return draft.model_copy(update={"pickup": pickup, "dropoff": dropoff, "avoid_zones": avoided})

    def enqueue(self, text: str, draft: TaskDraft, forecast_score: float | None = None) -> tuple[int, bool]:
        text = " ".join(text.split())
        with self.lock, self.sessions.begin() as session:
            clock = locked_clock(session)
            previous = session.scalar(select(Task).where(Task.raw_text == text,
                                      Task.created_at >= utcnow() - timedelta(seconds=60)).order_by(Task.id.desc()))
            if previous is not None:
                return previous.id, True
            zones = {zone.code: zone for zone in session.scalars(select(Zone))}
            pickup, dropoff = zones[draft.pickup], zones[draft.dropoff]
            if any(zone_cell(zone) not in self.grid.walkable or zone.blocked for zone in (pickup, dropoff)):
                raise DomainError("Pickup and destination must be accessible warehouse zones.")
            task = Task(raw_text=text, weight_kg=draft.weight_kg, min_capacity_kg=draft.min_capacity_kg,
                        pickup_zone_id=pickup.id, dropoff_zone_id=dropoff.id, priority=draft.priority,
                        deadline_min=draft.deadline_min, avoid_zones=draft.avoid_zones,
                        created_tick=clock.tick, forecast_demand_score=forecast_score)
            session.add(task)
            session.flush()
            record(session, "new_task", task_id=task.id, message=f"Delivery {task.id} queued.")
            return task.id, False

    def allocate(self, task_id: int) -> Allocation | None:
        """Allocate Agent tool: score the fleet for a new task and persist the choice."""
        with self.lock, self.sessions.begin() as session:
            locked_clock(session)
            task = session.get(Task, task_id)
            if task is None:
                raise DomainError("Task not found.", 404)
            return self.choose(session, task, list(session.scalars(select(Vehicle).order_by(Vehicle.id))))

    def choose(self, session: Session, task: Task, vehicles: list[Vehicle],
               kind: str = "assignment") -> Allocation | None:
        loaded = set(session.scalars(select(Task.vehicle_id).where(Task.status == "in_progress")))
        fleet = [Candidate(v.id, v.code, v.x, v.y, v.capacity_kg, v.battery_pct, v.status, v.id in loaded)
                 for v in vehicles]
        pickup = zone_cell(session.get(Zone, task.pickup_zone_id))
        ranked = score_vehicles(fleet, pickup, max(task.weight_kg, task.min_capacity_kg or 0), task.priority,
                                self.reachable(session, task, pickup))
        best = ranked[0] if ranked else None
        previous, task.allocated_vehicle_id = task.allocated_vehicle_id, best.vehicle_id if best else None
        if best and best.vehicle_id != previous:
            record(session, kind, task_id=task.id, vehicle_id=best.vehicle_id, score=best.score,
                   distance_m=best.distance_m, message=f"Task {task.id}: {best.reason}.")
        return best

    def reachable(self, session: Session, task: Task, pickup: Cell):
        by_code = {zone.code: zone for zone in session.scalars(select(Zone))}
        return self.grid.distances_to(pickup, blocked_cells(session) | self.avoid_cells(task, by_code))

    def avoid_cells(self, task: Task, by_code: dict[str, Zone]) -> frozenset[Cell]:
        cells: set[Cell] = set()
        for code in task.avoid_zones:
            if code.startswith("CORRIDOR_"):
                cells.update(self.corridors[code.removeprefix("CORRIDOR_")])
            elif code in by_code:
                cells.add(zone_cell(by_code[code]))
        return frozenset(cells)

    def replan(self, reason: str) -> dict[str, Any]:
        with self.lock, self.sessions.begin() as session:
            clock = locked_clock(session)
            vehicles = list(session.scalars(select(Vehicle).order_by(Vehicle.id).with_for_update()))
            zones = {zone.id: zone for zone in session.scalars(select(Zone))}
            by_code = {zone.code: zone for zone in zones.values()}
            tasks = list(session.scalars(select(Task).where(Task.status.in_(("queued", "assigned", "in_progress")))
                                         .order_by(Task.id)))
            loaded = {task.vehicle_id: task for task in tasks if task.status == "in_progress"}
            for task in tasks:
                if task.status == "assigned":
                    task.status, task.vehicle_id, task.route_order = "queued", None, None

            blocked = blocked_cells(session)
            candidates = [FleetVehicle(v.id, v.code, vehicle_cell(v), v.capacity_kg, v.battery_pct)
                          for v in vehicles if v.status not in {"down", "charging"} and v.id not in loaded]
            available = {vehicle.id for vehicle in candidates}
            deliveries = []
            for task in tasks:
                if task.status != "queued":
                    continue
                allocated = next((v for v in vehicles if v.id == task.allocated_vehicle_id), None)
                if (allocated is None or allocated.id not in available or vehicle_cell(allocated) not in
                        self.reachable(session, task, zone_cell(zones[task.pickup_zone_id]))):
                    # The allocated forklift went down, is charging, is loaded or is walled in: re-score.
                    self.choose(session, task, vehicles, "reallocated")
                deadline = None if task.deadline_min is None else (
                    task.created_tick + int(task.deadline_min * 60 / TICK_SECONDS) - clock.tick
                )
                deliveries.append(Delivery(task.id, zone_cell(zones[task.pickup_zone_id]),
                                           zone_cell(zones[task.dropoff_zone_id]),
                                           max(task.weight_kg, task.min_capacity_kg or 0), task.priority,
                                           deadline, self.avoid_cells(task, by_code),
                                           frozenset({task.allocated_vehicle_id} - {None})))
            result = optimize(self.grid, candidates, deliveries, blocked, self.settings.active_solver)

            reservations = ReservationTable()
            for vehicle in vehicles:
                reservations.reserve((vehicle_cell(vehicle),), owner=vehicle.code, hold_until=HORIZON)
                vehicle.path = []
            by_id = {task.id: task for task in tasks}
            ordered = sorted(vehicles, key=lambda v: self.schedule_order(v, loaded, result.routes, by_id))
            planned: dict[str, list[str]] = {}
            planned_ids = set()
            traveled_cost = 0
            warnings = list(result.warnings)
            self.retry_pending = False
            self.moved = False
            for vehicle in ordered:
                if vehicle.status in {"down", "charging"}:
                    continue
                work = [loaded[vehicle.id]] if vehicle.id in loaded else [
                    by_id[task_id] for task_id in result.routes.get(vehicle.id, [])
                ]
                reservations.release(vehicle.code)
                path, accepted, distance = self.schedule(vehicle, work, zones, by_code, blocked, reservations, clock.tick)
                reservations.reserve(path, owner=vehicle.code, hold_until=HORIZON)
                vehicle.path = [list(cell) for cell in path[1:]]
                vehicle.status = "en_route" if vehicle.path or vehicle.id in loaded else "idle"
                for order, task in enumerate(accepted):
                    if task.status != "in_progress":
                        task.status = "assigned"
                        task.vehicle_id = vehicle.id
                    task.route_order = order
                if accepted:
                    planned[str(vehicle.id)] = [zones[zone].code for task in accepted for zone in (
                        (task.dropoff_zone_id,) if task.status == "in_progress" else (task.pickup_zone_id, task.dropoff_zone_id)
                    )]
                queued_ids = {task.id for task in accepted if task.status == "assigned"}
                planned_ids.update(queued_ids)
                if len(accepted) < len(work):
                    self.retry_pending = True
                    warnings.append(f"{vehicle.code} is waiting for a clear path and will retry automatically.")
                if vehicle.id not in loaded:
                    traveled_cost += distance

            requested_ids = {task_id for ids in result.routes.values() for task_id in ids}
            # optimized_dist is the solver's distance, measured the same way as the FIFO baseline.
            plan = {**planned, "vehicle_routes": planned, "total_dist": traveled_cost,
                    "optimized_dist": result.total_dist, "objective": result.objective, "solver": result.solver}
            baseline = result.baseline_dist if planned_ids == requested_ids else None
            if planned or deliveries:
                session.add(RoutePlan(solver=result.solver, plan=plan, baseline_dist=baseline))
            record(session, "reopt", reason=reason, solver=result.solver, message="Fleet routes recalculated.")
            if any(task.status == "queued" for task in tasks):
                warnings.append("Unassigned deliveries stay queued until a capable forklift and feasible route are available.")
            return {"plan": plan, "warnings": list(dict.fromkeys(warnings))}

    def schedule_order(self, vehicle: Vehicle, loaded: dict, routes: dict, tasks: dict) -> tuple[int, int, int]:
        work = routes.get(vehicle.id, [])
        return (0 if vehicle.id in loaded else 1,
                min((PRIORITIES[tasks[task_id].priority] for task_id in work), default=3), vehicle.id)

    def schedule(self, vehicle: Vehicle, tasks: list[Task], zones: dict[int, Zone], by_code: dict[str, Zone],
                 blocked: frozenset[Cell], reservations: ReservationTable, tick: int
                 ) -> tuple[list[Cell], list[Task], int]:
        start = vehicle_cell(vehicle)
        path, accepted = [start], []
        for task in tasks:
            stops = [zone_cell(zones[task.dropoff_zone_id])]
            if task.status != "in_progress":
                stops.insert(0, zone_cell(zones[task.pickup_zone_id]))
            avoid = blocked | self.avoid_cells(task, by_code)
            trial = list(path)
            for stop in stops:
                stage = find_path(self.grid, trial[-1], stop, blocked=avoid, reservations=reservations,
                                  start_tick=len(trial) - 1, horizon=HORIZON - len(trial) + 1,
                                  owner=vehicle.code, allow_blocked_start=True)
                if stage is None:
                    break
                trial.extend(stage[1:])
            else:
                deadline = task.created_tick + int(task.deadline_min * 60 / TICK_SECONDS) if task.deadline_min else None
                if task.status == "in_progress" or deadline is None or tick + len(trial) - 1 <= deadline:
                    path = trial
                    accepted.append(task)
        distance = sum(a != b for a, b in zip(path, path[1:]))
        for parking in sorted(self.grid.parking_cells, key=lambda cell: (abs(cell[0] - path[-1][0]) +
                                                                       abs(cell[1] - path[-1][1]), cell)):
            if not accepted and start in self.grid.parking_cells:
                return path, accepted, distance
            route_home = find_path(self.grid, path[-1], parking, blocked=blocked, reservations=reservations,
                                   start_tick=len(path) - 1, horizon=HORIZON - len(path) + 1, owner=vehicle.code,
                                   goal_hold_until=HORIZON, allow_blocked_start=True)
            if route_home is not None:
                return [*path, *route_home[1:]], accepted, distance
        if all(reservations.cell_free(path[-1], future, vehicle.code) for future in range(len(path), HORIZON + 1)):
            return path, accepted, distance
        return [start], [], 0

    def tick(self) -> str | None:
        with self.lock, self.sessions.begin() as session:
            clock = locked_clock(session)
            if not clock.running:
                return None
            vehicles = list(session.scalars(select(Vehicle)))
            blocked = blocked_cells(session)
            current = {v.id: vehicle_cell(v) for v in vehicles}
            next_cells = {v.id: tuple(v.path[0]) if v.path and v.status == "en_route" else current[v.id]
                          for v in vehicles}
            if any(next_cells[v.id] in blocked and next_cells[v.id] != current[v.id] for v in vehicles):
                return "path_blocked"
            if len(set(next_cells.values())) != len(next_cells) or any(
                next_cells[v.id] == current[w.id] and next_cells[w.id] == current[v.id]
                for index, v in enumerate(vehicles) for w in vehicles[index + 1:]
            ):
                record(session, "congestion", message="Movement held to prevent a vehicle conflict.")
                return "congestion"

            clock.tick += 1
            zones = {zone.id: zone for zone in session.scalars(select(Zone))}
            zone_at = {zone_cell(zone): zone.id for zone in zones.values() if zone.kind != "restricted"}
            tasks = defaultdict(list)
            for task in session.scalars(select(Task).where(Task.status.in_(("assigned", "in_progress")))
                                        .order_by(Task.route_order, Task.id)):
                tasks[task.vehicle_id].append(task)
            delivered = False
            for vehicle in vehicles:
                if vehicle.status != "en_route":
                    continue
                work = tasks[vehicle.id]
                delivered |= self.service_stops(session, vehicle, work, zones, clock.tick - 1)
                self.moved |= next_cells[vehicle.id] != current[vehicle.id]
                vehicle.x, vehicle.y = next_cells[vehicle.id]
                vehicle.zone_id = zone_at.get(vehicle_cell(vehicle))
                vehicle.path = vehicle.path[1:]
                delivered |= self.service_stops(session, vehicle, work, zones, clock.tick)
                if not vehicle.path and not any(task.status == "in_progress" for task in work):
                    vehicle.status = "idle"
            if delivered and session.scalar(select(Task.id).where(Task.status == "queued").limit(1)):
                return "delivery"
            # Retrying only helps once another forklift has moved out of the way.
            # A slow retry covers the rare case where every forklift is holding.
            if self.retry_pending and (self.moved and clock.tick % RETRY_TICKS == 0
                                       or clock.tick % (RETRY_TICKS * 15) == 0):
                return "reservation_retry"
            return None

    def service_stops(self, session: Session, vehicle: Vehicle, work: list[Task],
                      zones: dict[int, Zone], tick: int) -> bool:
        delivered = False
        while work:
            task = work[0]
            cell = vehicle_cell(vehicle)
            if task.status == "assigned" and cell == zone_cell(zones[task.pickup_zone_id]):
                task.status = "in_progress"
                if task.weight_kg:
                    record(session, "pickup", task_id=task.id, vehicle_id=vehicle.id,
                           message=f"{vehicle.code} collected {task.weight_kg} kg.")
            if task.status != "in_progress" or cell != zone_cell(zones[task.dropoff_zone_id]):
                break
            task.status, task.completed_tick = "done", tick
            work.pop(0)
            delivered = True
            destination = zones[task.dropoff_zone_id].code
            kind = "delivery" if task.weight_kg else "repositioned"
            action = "delivered" if task.weight_kg else "repositioned"
            record(session, kind, task_id=task.id, vehicle_id=vehicle.id,
                   message=f"{vehicle.code} {action} to {destination}.")
        return delivered

    def latest_plan(self) -> dict[str, Any] | None:
        with self.sessions() as session:
            plan = session.scalar(select(RoutePlan).order_by(RoutePlan.id.desc()).limit(1))
            return plan.plan if plan else None

    def change_blocked(self, cells: list[Cell], blocked: bool, source: str = "manual") -> bool:
        if any(cell not in self.grid.walkable for cell in cells):
            raise DomainError("Choose an open warehouse grid cell to block or reopen.")
        with self.lock, self.sessions.begin() as session:
            locked_clock(session)
            existing = { (row.x, row.y): row for row in session.scalars(select(BlockedCell)
                         .where(BlockedCell.source == source)) }
            changed = set(cells) - existing.keys() if blocked else set(cells) & existing.keys()
            for cell in sorted(changed):
                if blocked:
                    session.add(BlockedCell(x=cell[0], y=cell[1], source=source))
                else:
                    session.delete(existing[cell])
            if changed:
                kind = "cv_obstacle" if source.startswith("cv:") and blocked else "path_blocked"
                record(session, kind, cells=sorted(changed), blocked=blocked,
                       message=f"{len(changed)} grid cells {'blocked' if blocked else 'reopened'}.")
            return bool(changed)

    def set_running(self) -> None:
        with self.lock, self.sessions.begin() as session:
            locked_clock(session).running = True

    def task(self, task_id: int) -> dict[str, Any]:
        with self.sessions() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise DomainError("Task not found.", 404)
            zones = {zone.id: zone for zone in session.scalars(select(Zone))}
            return task_info(task, zones)

    def tasks(self) -> list[dict[str, Any]]:
        with self.sessions() as session:
            zones = {zone.id: zone for zone in session.scalars(select(Zone))}
            return [task_info(task, zones) for task in session.scalars(select(Task).order_by(Task.id.desc()))]

    def patch_task(self, task_id: int, patch: TaskPatch) -> bool:
        with self.lock, self.sessions.begin() as session:
            locked_clock(session)
            task = session.get(Task, task_id)
            if task is None:
                raise DomainError("Task not found.", 404)
            if task.status == "in_progress" and patch.status:
                raise DomainError("Deliver the loaded cargo before cancelling this task.", 409)
            if task.status in {"done", "failed"}:
                return False
            if patch.status:
                task.status, task.vehicle_id, task.route_order = "failed", None, None
                record(session, "task_cancelled", task_id=task_id, message=f"Delivery {task_id} cancelled.")
            if patch.priority:
                task.priority = patch.priority
            return bool(patch.status or patch.priority)

    def add_vehicle(self, data: VehicleCreate) -> dict[str, Any]:
        with self.lock, self.sessions.begin() as session:
            locked_clock(session)
            occupied = {vehicle_cell(vehicle) for vehicle in session.scalars(select(Vehicle))}
            if session.scalar(select(Vehicle.id).where(Vehicle.code == data.code)):
                raise DomainError("A forklift with that code already exists.", 409)
            zone = session.get(Zone, data.zone_id) if data.zone_id is not None else None
            if data.zone_id is not None and zone is None:
                raise DomainError("Choose a valid starting zone.")
            cell = zone_cell(zone) if zone else next((p for p in self.grid.parking_cells if p not in occupied), None)
            if cell is None or cell in occupied or cell not in self.grid.walkable or cell in blocked_cells(session):
                raise DomainError("Choose a free, open starting zone.", 409)
            vehicle = Vehicle(**data.model_dump(), x=cell[0], y=cell[1])
            if vehicle.battery_pct == 0:
                vehicle.status = "down"
            session.add(vehicle)
            session.flush()
            return vehicle_info(vehicle)

    def patch_vehicle(self, vehicle_id: int, patch: VehiclePatch) -> None:
        with self.lock, self.sessions.begin() as session:
            locked_clock(session)
            vehicle = session.get(Vehicle, vehicle_id)
            if vehicle is None:
                raise DomainError("Forklift not found.", 404)
            if patch.battery_pct is not None:
                vehicle.battery_pct = patch.battery_pct
            if patch.status:
                vehicle.status = patch.status
            if vehicle.battery_pct == 0:
                vehicle.status = "down"
            record(session, "vehicle_down" if vehicle.status == "down" else "vehicle_updated",
                   vehicle_id=vehicle_id, message=f"{vehicle.code} status updated.")

    def snapshot(self) -> dict[str, Any]:
        with self.sessions() as session:
            clock = session.get(SimClock, 1)
            tasks = defaultdict(list)
            for task in session.scalars(select(Task).where(Task.status.in_(("assigned", "in_progress")))
                                        .order_by(Task.route_order, Task.id)):
                tasks[task.vehicle_id].append(task)
            vehicles = [vehicle_info(vehicle, next(iter(tasks[vehicle.id]), None), clock.tick)
                        for vehicle in session.scalars(select(Vehicle).order_by(Vehicle.id))]
            zones = [{"id": z.id, "name": z.name, "code": z.code, "x": z.x, "y": z.y, "z": z.z,
                      "kind": z.kind, "blocked": z.blocked, "omniverse_prim_path": z.omniverse_prim_path}
                     for z in session.scalars(select(Zone))]
            events = list(session.scalars(select(Event).order_by(Event.id.desc()).limit(20)))
            plan = session.scalar(select(RoutePlan).order_by(RoutePlan.id.desc()).limit(1))
            return {"t": clock.tick, "running": clock.running, "vehicles": vehicles, "zones": zones,
                    "events": [event_info(event) for event in reversed(events)], "width": self.grid.width,
                    "height": self.grid.height, "walkable_cells": sorted(self.grid.walkable),
                    "blocked_cells": sorted(blocked_cells(session) | self.restricted),
                    "corridor_cells": {code: sorted(cells) for code, cells in self.corridors.items()},
                    "solver": plan.solver if plan else self.settings.active_solver, "sim": self.settings.active_sim}

    def render(self) -> dict[str, Any]:
        """Simulate Agent tool: push the current scene to the active renderer and return its frame."""
        return self.renderer.render(self.snapshot())


def normalize(text: str) -> str:
    return "".join(character for character in text.lower() if character.isalnum())
