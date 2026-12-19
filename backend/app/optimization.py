from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .sim.grid import EMPTY_CELLS, Cell, WarehouseGrid


@dataclass(frozen=True)
class FleetVehicle:
    id: int
    code: str
    cell: Cell
    capacity_kg: int
    battery_pct: int


@dataclass(frozen=True)
class Delivery:
    id: int
    pickup: Cell
    dropoff: Cell
    required_kg: int
    priority: str = "normal"
    deadline_ticks: int | None = None
    avoid_cells: frozenset[Cell] = EMPTY_CELLS
    # Forklifts the Allocate Agent permits for this job; None permits any capable forklift.
    vehicle_ids: frozenset[int] | None = None


@dataclass(frozen=True)
class OptimizeResult:
    routes: dict[int, list[int]]
    total_dist: int
    baseline_dist: int | None
    objective: int | float
    solver: str
    warnings: list[str]


@dataclass(frozen=True)
class RoutingProblem:
    jobs: tuple[Delivery, ...]
    starts: tuple[int, ...]
    end: int
    costs: tuple[tuple[int, ...], ...]
    eligible: tuple[tuple[int, ...], ...]
    deadlines: tuple[int, ...]
    penalties: tuple[int, ...]
    horizon: int


PRIORITIES = {"low": 0, "normal": 0, "high": 1, "urgent": 2}


def optimize(
    grid: WarehouseGrid,
    vehicles: Sequence[FleetVehicle],
    deliveries: Sequence[Delivery],
    blocked: Iterable[Cell] = EMPTY_CELLS,
    solver: str = "ortools",
) -> OptimizeResult:
    """Solve open vehicle routes with one load at a time and whole-job delivery deadlines."""
    if solver not in {"ortools", "cuopt"}:
        raise ValueError(f"Unknown VRP solver {solver}.")
    if len({vehicle.id for vehicle in vehicles}) != len(vehicles):
        raise ValueError("Vehicle IDs must be unique.")
    if len({delivery.id for delivery in deliveries}) != len(deliveries):
        raise ValueError("Delivery IDs must be unique.")

    ordered_vehicles = tuple(sorted(vehicles, key=lambda vehicle: (-vehicle.battery_pct, vehicle.id)))
    blocked_cells = frozenset(blocked)
    problem, warnings = _build_problem(grid, ordered_vehicles, deliveries, blocked_cells)
    if not problem.jobs:
        return OptimizeResult({vehicle.id: [] for vehicle in ordered_vehicles}, 0, 0, 0, solver, warnings)

    if solver == "cuopt":
        try:
            routes = _solve_cuopt(problem)
            total_dist, assigned = _evaluate(problem, routes)
        except Exception as error:
            warnings.append(f"cuOpt is unavailable ({type(error).__name__}). Used OR-Tools instead.")
            solver = "ortools"

    if solver == "ortools":
        solution = _solve_ortools(problem)
        if solution is None:
            warnings.append("OR-Tools did not find a plan within the solve limit. The tasks remain queued.")
            return OptimizeResult({vehicle.id: [] for vehicle in ordered_vehicles}, 0, None, 0, solver, warnings)
        routes = solution
        total_dist, assigned = _evaluate(problem, routes)

    missing = set(range(len(problem.jobs))) - assigned
    for index in sorted(missing):
        warnings.append(f"Task {problem.jobs[index].id} remains queued because no feasible slot was found.")
    objective = total_dist + sum(problem.penalties[index] for index in missing)
    baseline = _fifo_baseline(problem, assigned)
    id_routes = {
        vehicle.id: [problem.jobs[job_index].id for job_index in route]
        for vehicle, route in zip(ordered_vehicles, routes, strict=True)
    }
    return OptimizeResult(id_routes, total_dist, baseline, objective, solver, warnings)


def _build_problem(
    grid: WarehouseGrid,
    vehicles: Sequence[FleetVehicle],
    deliveries: Sequence[Delivery],
    blocked: frozenset[Cell],
) -> tuple[RoutingProblem, list[str]]:
    jobs = []
    eligible = []
    warnings = []
    onward_distances = []
    approach_distances = []
    for job in deliveries:
        capable = [index for index, vehicle in enumerate(vehicles) if vehicle.capacity_kg >= job.required_kg]
        allowed = tuple(index for index in capable
                        if job.vehicle_ids is None or vehicles[index].id in job.vehicle_ids)
        if not capable:
            warnings.append(f"Task {job.id} remains queued because no available forklift can carry its load.")
            continue
        if not allowed:
            warnings.append(f"Task {job.id} remains queued because no capable forklift can reach its pickup.")
            continue
        avoid = blocked | job.avoid_cells
        onward = grid.shortest_distance(job.pickup, job.dropoff, avoid)
        if onward is None:
            warnings.append(f"Task {job.id} remains queued because its pickup and drop-off are disconnected.")
            continue
        if job.deadline_ticks is not None and onward > job.deadline_ticks:
            warnings.append(f"Task {job.id} remains queued because its deadline cannot be met.")
            continue
        jobs.append(job)
        eligible.append(allowed)
        onward_distances.append(onward)
        approach_distances.append(grid.distances_to(job.pickup, avoid))

    starts = tuple(range(len(jobs), len(jobs) + len(vehicles)))
    end = len(jobs) + len(vehicles)
    # An open route arrives at a job after its load has been dropped off. The arc
    # includes both its empty approach and loaded leg under that job's restrictions.
    origin_cells = [job.dropoff for job in jobs] + [vehicle.cell for vehicle in vehicles]
    arcs = [
        [None if source not in approach else approach[source] + onward
         for approach, onward in zip(approach_distances, onward_distances, strict=True)]
        for source in origin_cells
    ]
    max_cost = max((arc for row in arcs for arc in row if arc is not None), default=0)
    horizon = max(1, max_cost * len(jobs))
    unreachable = horizon + 1
    costs = []
    for row_index, row in enumerate(arcs):
        costs.append(tuple(
            [0 if row_index == column else unreachable if arc is None else arc for column, arc in enumerate(row)]
            + [0 if row_index == start else unreachable for start in starts] + [0]
        ))
    costs.append((unreachable,) * end + (0,))
    deadlines = tuple(horizon if job.deadline_ticks is None else min(horizon, job.deadline_ticks) for job in jobs)
    # Dropping one task costs more than any whole plan's distance. Each priority
    # tier outweighs the combined penalties of every task in lower tiers.
    penalties = tuple(unreachable * (len(jobs) + 1) ** PRIORITIES.get(job.priority, 0) for job in jobs)
    return RoutingProblem(
        tuple(jobs), starts, end, tuple(costs), tuple(eligible), deadlines, penalties, horizon
    ), warnings


def _solve_ortools(problem: RoutingProblem) -> list[list[int]] | None:
    manager = pywrapcp.RoutingIndexManager(
        len(problem.costs), len(problem.starts), list(problem.starts), [problem.end] * len(problem.starts)
    )
    routing = pywrapcp.RoutingModel(manager)

    def transit(start: int, end: int) -> int:
        return problem.costs[manager.IndexToNode(start)][manager.IndexToNode(end)]

    transit_index = routing.RegisterTransitCallback(transit)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_index)
    routing.AddDimension(transit_index, 0, problem.horizon, True, "TravelTime")
    time_window = routing.GetDimensionOrDie("TravelTime")
    for node, (eligible, deadline, penalty) in enumerate(zip(
        problem.eligible, problem.deadlines, problem.penalties, strict=True,
    )):
        index = manager.NodeToIndex(node)
        routing.AddDisjunction([index], penalty)
        routing.VehicleVar(index).SetValues([-1, *eligible])
        time_window.CumulVar(index).SetMax(deadline)

    parameters = pywrapcp.DefaultRoutingSearchParameters()
    parameters.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    parameters.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GREEDY_DESCENT
    parameters.time_limit.FromSeconds(2)
    assignment = routing.SolveWithParameters(parameters)
    if assignment is None:
        return None

    routes = []
    for vehicle in range(len(problem.starts)):
        route = []
        index = assignment.Value(routing.NextVar(routing.Start(vehicle)))
        while not routing.IsEnd(index):
            route.append(manager.IndexToNode(index))
            index = assignment.Value(routing.NextVar(index))
        routes.append(route)
    return routes


def _solve_cuopt(problem: RoutingProblem) -> list[list[int]]:
    import cudf
    from cuopt import routing

    vehicle_count = len(problem.starts)
    job_count = len(problem.jobs)
    model = routing.DataModel(len(problem.costs), vehicle_count, job_count)
    costs = cudf.DataFrame([list(row) for row in problem.costs], dtype="float32")
    model.add_cost_matrix(costs)
    model.add_transit_time_matrix(costs.copy(deep=True))
    model.set_vehicle_locations(cudf.Series(problem.starts, dtype="int32"),
                                cudf.Series([problem.end] * vehicle_count, dtype="int32"))
    model.set_vehicle_time_windows(cudf.Series([0] * vehicle_count, dtype="int32"),
                                   cudf.Series([problem.horizon] * vehicle_count, dtype="int32"))
    model.set_order_locations(cudf.Series(range(job_count), dtype="int32"))
    model.set_order_time_windows(cudf.Series([0] * job_count, dtype="int32"),
                                 cudf.Series(problem.deadlines, dtype="int32"))
    model.set_order_prizes(cudf.Series(problem.penalties, dtype="float32"))
    model.set_objective_function(cudf.Series([routing.Objective.COST, routing.Objective.PRIZE]),
                                 cudf.Series([1.0, 1.0], dtype="float32"))
    for job, vehicles in enumerate(problem.eligible):
        model.add_order_vehicle_match(job, cudf.Series(vehicles, dtype="int32"))

    settings = routing.SolverSettings()
    settings.set_time_limit(2.0)
    solution = routing.Solve(model, settings)
    if solution.get_status() != 0:
        raise RuntimeError("cuOpt did not return a feasible assignment.")
    routes = [[] for _ in problem.starts]
    for row in solution.get_route().to_pandas().itertuples(index=False):
        if 0 <= row.location < job_count and 0 <= row.truck_id < vehicle_count:
            routes[int(row.truck_id)].append(int(row.location))
    return routes


def _evaluate(problem: RoutingProblem, routes: list[list[int]]) -> tuple[int, set[int]]:
    distance = 0
    assigned = set()
    for vehicle, (start, route) in enumerate(zip(problem.starts, routes, strict=True)):
        current = start
        arrived = 0
        for job in route:
            if job in assigned or not 0 <= job < len(problem.jobs) or vehicle not in problem.eligible[job]:
                raise ValueError("The solver returned an invalid assignment.")
            arrived += problem.costs[current][job]
            if arrived > problem.deadlines[job]:
                raise ValueError("The solver returned an unreachable stop or missed a deadline.")
            assigned.add(job)
            current = job
        distance += arrived
    return distance, assigned


def _fifo_baseline(problem: RoutingProblem, assigned: set[int]) -> int | None:
    """Run a greedy FIFO policy for exactly the jobs selected by the optimizer."""
    current = list(problem.starts)
    times = [0] * len(current)
    for job in sorted(assigned):
        candidates = [
            (problem.costs[current[vehicle]][job], vehicle) for vehicle in problem.eligible[job]
            if times[vehicle] + problem.costs[current[vehicle]][job] <= problem.deadlines[job]
        ]
        if not candidates:
            return None
        cost, vehicle = min(candidates)
        current[vehicle] = job
        times[vehicle] += cost
    return sum(times)
