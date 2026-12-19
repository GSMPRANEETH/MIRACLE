from collections import deque
from dataclasses import dataclass, field
from math import dist
from pathlib import Path
from typing import Any
from uuid import uuid4

import networkx as nx
from ortools.sat.python import cp_model

from warehouse import load_map

from .models import DeliveryRequest


MAP_PATH = Path(__file__).resolve().parents[1] / "warehouse.gazebo.json"
SPEED_M_S = 2.0


class WarehouseError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


@dataclass
class Forklift:
    id: str
    capacity_kg: int
    battery_pct: int
    waypoint: str


@dataclass(frozen=True)
class Step:
    lane_id: str
    start: str
    end: str
    meters: float


@dataclass(frozen=True)
class Preview:
    id: str
    delivery: DeliveryRequest
    forklift: Forklift
    approach: tuple[Step, ...]
    onward: tuple[Step, ...]

    def snapshot(self) -> dict[str, Any]:
        approach_m = sum(step.meters for step in self.approach)
        delivery_m = sum(step.meters for step in self.onward)
        distance_m = approach_m + delivery_m
        eta = distance_m / SPEED_M_S
        deadline = self.delivery.deadline_minutes
        return {
            "preview_id": self.id,
            "forklift_id": self.forklift.id,
            "lane_ids": [step.lane_id for step in (*self.approach, *self.onward)],
            "approach_m": approach_m,
            "delivery_m": delivery_m,
            "distance_m": distance_m,
            "eta_seconds": eta,
            "estimated_late": deadline is not None and eta > deadline * 60,
        }


@dataclass
class Trip:
    id: str
    delivery: DeliveryRequest
    forklift: Forklift
    steps: deque[Step]
    due_at: float | None
    phase: str = "to_pickup"
    progress_m: float = 0
    traveled_m: float = 0
    held: bool = False
    replan_at_waypoint: bool = False

    def snapshot(self, now: float) -> dict[str, Any]:
        remaining = None if self.held else sum(step.meters for step in self.steps) - self.progress_m
        eta = None if remaining is None else remaining / SPEED_M_S
        return {
            "id": self.id,
            "delivery": self.delivery.model_dump(),
            "forklift_id": self.forklift.id,
            "status": "held" if self.held else self.phase,
            "lane_ids": [step.lane_id for step in self.steps],
            "remaining_m": remaining,
            "eta_seconds": eta,
            "traveled_m": self.traveled_m,
            "loaded": self.phase == "to_dropoff",
            "estimated_late": self.due_at is not None and now + (eta or 0) > self.due_at,
        }


@dataclass
class WarehouseSimulation:
    map: dict[str, Any] = field(default_factory=lambda: load_map(MAP_PATH))
    revision: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.points = {entry["id"]: (entry["x_m"], entry["y_m"]) for entry in self.map["waypoints"]}
        self.locations = {entry["id"]: entry["waypoint_id"] for entry in self.map["locations"]}
        self.location_names = {entry["id"]: entry["name"] for entry in self.map["locations"]}
        self.lanes = {entry["id"]: entry for entry in self.map["lanes"]}
        self.reset()

    def reset(self) -> None:
        self.fleet = [Forklift("F-01", 300, 76, "WP_PRODUCTION"), Forklift("F-02", 900, 92, "WP_OUTBOUND")]
        self.blocked: set[str] = set()
        self.events: list[dict[str, Any]] = []
        self.trip: Trip | None = None
        self.pending: Preview | None = None
        self.simulation_seconds = 0.0
        self.revision += 1

    def event(self, kind: str, message: str) -> None:
        self.events.append({"id": len(self.events) + 1, "kind": kind, "message": message})

    @property
    def active_trip(self) -> Trip | None:
        return self.trip if self.trip and self.trip.phase != "completed" else None

    def validate_delivery(self, delivery: DeliveryRequest) -> None:
        if delivery.pickup_id not in self.locations or delivery.dropoff_id not in self.locations:
            raise WarehouseError("Choose a pickup and destination from the warehouse map.", 422)
        if delivery.pickup_id == delivery.dropoff_id:
            raise WarehouseError("Pickup and destination must be different.", 422)
        unknown = set(delivery.avoid_lane_ids) - self.lanes.keys()
        if unknown:
            raise WarehouseError(f"Unknown lanes to avoid: {', '.join(sorted(unknown))}.", 422)

    def graph(self, forklift: Forklift, delivery: DeliveryRequest) -> nx.Graph:
        occupied = {other.waypoint for other in self.fleet if other.id != forklift.id}
        blocked_lanes = self.blocked.union(delivery.avoid_lane_ids)
        graph = nx.Graph()
        graph.add_nodes_from(sorted(self.points.keys() - occupied))
        for lane_id, lane in sorted(self.lanes.items()):
            start, end = lane["start"], lane["end"]
            if lane["is_open"] and lane_id not in blocked_lanes and start in graph and end in graph:
                if not graph.has_edge(start, end):
                    graph.add_edge(start, end, lane_id=lane_id, meters=dist(self.points[start], self.points[end]))
        return graph

    def preview(self, delivery: DeliveryRequest) -> Preview:
        if self.active_trip:
            raise WarehouseError("Finish the current delivery before previewing another.")
        self.validate_delivery(delivery)
        pickup = self.locations[delivery.pickup_id]
        destination = self.locations[delivery.dropoff_id]
        required = max(delivery.weight_kg, delivery.min_capacity_kg or 0)
        eligible = [forklift for forklift in self.fleet if forklift.capacity_kg >= required]
        if not eligible:
            raise WarehouseError(f"No available forklift can carry the required {required:g} kg.")

        candidates = []
        for forklift in eligible:
            graph = self.graph(forklift, delivery)
            try:
                approach = shortest_steps(graph, forklift.waypoint, pickup)
                onward = shortest_steps(graph, pickup, destination)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                continue
            candidates.append(Preview(uuid4().hex, delivery, forklift, approach, onward))
        if not candidates:
            raise WarehouseError("No open route reaches both locations with an eligible forklift.")

        model = cp_model.CpModel()
        choices = [model.new_bool_var(candidate.forklift.id) for candidate in candidates]
        model.add_exactly_one(choices)
        costs = [
            round(sum(step.meters for step in (*candidate.approach, *candidate.onward)) * 1000)
            * len(candidates) + index
            for index, candidate in enumerate(candidates)
        ]
        model.minimize(sum(choice * cost for choice, cost in zip(choices, costs, strict=True)))
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        if solver.solve(model) != cp_model.OPTIMAL:
            raise WarehouseError("The route optimizer did not produce an assignment.")
        self.pending = next(candidate for candidate, choice in zip(candidates, choices, strict=True)
                            if solver.boolean_value(choice))
        return self.pending

    def start(self, preview_id: str) -> None:
        if self.trip and self.trip.id == preview_id:
            return
        if self.active_trip:
            raise WarehouseError("A delivery is already running.")
        preview = self.pending
        if preview is None or preview.id != preview_id:
            raise WarehouseError("The route preview has expired. Preview the delivery again.")
        deadline = preview.delivery.deadline_minutes
        due_at = None if deadline is None else self.simulation_seconds + deadline * 60
        self.trip = Trip(preview.id, preview.delivery, preview.forklift,
                         deque((*preview.approach, *preview.onward)), due_at)
        self.pending = None
        self.event("started", f"{self.trip.forklift.id} dispatched to collect the load.")
        self.arrive(self.trip)
        self.revision += 1

    def set_lane(self, lane_id: str, blocked: bool) -> None:
        lane = self.lanes.get(lane_id)
        if lane is None:
            raise WarehouseError("That lane does not exist.", 404)
        if not lane["is_open"]:
            raise WarehouseError("That crossing is permanently restricted.", 422)
        if blocked == (lane_id in self.blocked):
            return
        if blocked:
            self.blocked.add(lane_id)
        else:
            self.blocked.remove(lane_id)
        self.pending = None
        label = lane_id.removeprefix("LANE_").replace("_", " ").capitalize()
        self.event("lane", f"{label} lane {'closed' if blocked else 'reopened'}.")
        if trip := self.active_trip:
            self.replan(trip)
        self.revision += 1

    def replan(self, trip: Trip) -> None:
        trip.replan_at_waypoint = False
        previous = tuple(trip.steps)
        # Mid-lane, the forklift finishes its current lane and the new route starts at that lane's end.
        current = trip.steps[0] if trip.progress_m and trip.steps else None
        origin = current.end if current else trip.forklift.waypoint
        prefix = (current,) if current else ()
        graph = self.graph(trip.forklift, trip.delivery)
        destination = self.locations[trip.delivery.dropoff_id]
        pickup = self.locations[trip.delivery.pickup_id]
        try:
            if trip.phase == "to_pickup" and not (current and current.end == pickup):
                approach = shortest_steps(graph, origin, pickup)
                steps = (*prefix, *approach, *shortest_steps(graph, pickup, destination))
            else:
                steps = (*prefix, *shortest_steps(graph, origin, destination))
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            if current:
                # Reach the next waypoint first, then hold there.
                trip.steps = deque(prefix)
                trip.replan_at_waypoint = True
                return
            if not trip.held:
                self.event("held", "Delivery held at a waypoint until a route reopens.")
            trip.held = True
            trip.steps.clear()
            return
        if trip.held:
            self.event("rerouted", "Route reopened. Delivery resumed.")
        elif steps != previous:
            self.event("rerouted", "Route updated from the forklift's current waypoint.")
        trip.held = False
        trip.steps = deque(steps)

    def arrive(self, trip: Trip) -> None:
        if trip.phase == "to_pickup" and trip.forklift.waypoint == self.locations[trip.delivery.pickup_id]:
            trip.phase = "to_dropoff"
            self.event("picked_up", f"{trip.delivery.weight_kg:g} kg loaded onto {trip.forklift.id}.")
        elif trip.phase == "to_dropoff" and trip.forklift.waypoint == self.locations[trip.delivery.dropoff_id]:
            trip.phase = "completed"
            trip.steps.clear()
            destination = self.location_names[trip.delivery.dropoff_id]
            self.event("completed", f"Delivery completed at {destination}.")

    def advance(self, seconds: float) -> None:
        trip = self.active_trip
        if trip is None:
            return
        self.simulation_seconds += seconds
        self.revision += 1
        budget = seconds * SPEED_M_S
        while trip.steps and budget > 0:
            step = trip.steps[0]
            remaining = step.meters - trip.progress_m
            moved = min(remaining, budget)
            trip.traveled_m += moved
            budget -= moved
            if moved < remaining:
                trip.progress_m += moved
                break
            trip.steps.popleft()
            trip.progress_m = 0
            trip.forklift.waypoint = step.end
            self.arrive(trip)
            if trip.replan_at_waypoint and trip.phase != "completed":
                self.replan(trip)
        if trip.phase == "completed":
            self.simulation_seconds -= budget / SPEED_M_S

    def snapshot(self, gemini_available: bool) -> dict[str, Any]:
        fleet = []
        active = self.active_trip
        for forklift in self.fleet:
            assigned = active is not None and forklift.id == active.forklift.id
            x, y = self.points[forklift.waypoint]
            if assigned and active.steps:
                step = active.steps[0]
                end_x, end_y = self.points[step.end]
                progress = active.progress_m / step.meters
                x += (end_x - x) * progress
                y += (end_y - y) * progress
            fleet.append({"id": forklift.id, "capacity_kg": forklift.capacity_kg,
                          "battery_pct": forklift.battery_pct, "status": "assigned" if assigned else "available",
                          "x_m": x, "y_m": y})
        return {
            "map": self.map,
            "gemini_available": gemini_available,
            "revision": self.revision,
            "blocked_lane_ids": sorted(self.blocked),
            "simulation_seconds": self.simulation_seconds,
            "fleet": fleet,
            "trip": self.trip.snapshot(self.simulation_seconds) if self.trip else None,
            "events": self.events[-12:],
        }


def shortest_steps(graph: nx.Graph, start: str, end: str) -> tuple[Step, ...]:
    path = nx.shortest_path(graph, start, end, weight="meters")
    return tuple(Step(graph[a][b]["lane_id"], a, b, graph[a][b]["meters"])
                 for a, b in zip(path, path[1:]))
