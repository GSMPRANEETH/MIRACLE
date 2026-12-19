from sqlalchemy import select

from .config import TICK_SECONDS
from .models import MlForecast, RoutePlan, Task, Vehicle, Zone
from .ml.demand_forecast import LOOKBACK, forecast_demand


def analytics(sessions, default_solver: str) -> dict:
    with sessions() as session:
        batches = list(session.scalars(select(RoutePlan).order_by(RoutePlan.id.desc()).limit(20)))
        vehicles = list(session.scalars(select(Vehicle)))
        deliveries = list(session.scalars(select(Task).where(Task.status == "done", Task.weight_kg > 0)))
        active = [v for v in vehicles if v.status == "en_route"]
        estimates = [len(v.path) * TICK_SECONDS for v in active if v.path]
        # Report the newest batch that planned real work; empty replans after the queue drains carry no comparison.
        newest = session.scalar(select(RoutePlan).where(RoutePlan.baseline_dist > 0)
                                .order_by(RoutePlan.id.desc()).limit(1))
        baseline = newest.baseline_dist if newest else None
        distance = solver_distance(newest) if newest else None

        return {"naive_dist": baseline, "optimized_dist": distance,
                "savings_pct": 100 * (baseline - distance) / baseline if baseline else None,
                "utilization": 100 * len(active) / len(vehicles) if vehicles else 0,
                "delivered": len(deliveries), "avg_eta_seconds": sum(estimates) / len(estimates) if estimates else None,
                "solver": batches[0].solver if batches else default_solver,
                "batches": [{"batch_id": str(p.batch_id), "solver": p.solver, "naive_dist": p.baseline_dist,
                             "optimized_dist": solver_distance(p)} for p in batches]}


def solver_distance(plan: RoutePlan) -> int:
    return plan.plan.get("optimized_dist", plan.plan["total_dist"])


def forecast(sessions, demo_mode: bool = False) -> list[dict]:
    with sessions.begin() as session:
        zones = {z.code: z for z in session.scalars(select(Zone).where(Zone.kind.in_(("storage", "dock"))))}
        buckets = {code: [0] * LOOKBACK for code in zones}
        ids = {z.id: z.code for z in zones.values()}
        tasks = list(session.scalars(select(Task).where(Task.weight_kg > 0).order_by(Task.created_tick)))
        if demo_mode and "A3" in buckets:
            buckets["A3"] = [1, 2, 4, 5, 6, 8]
        ticks_per_bucket = int(15 * 60 / TICK_SECONDS)
        last = tasks[-1].created_tick // ticks_per_bucket if tasks else 0
        for task in tasks:
            offset = last - task.created_tick // ticks_per_bucket
            if offset < LOOKBACK and (code := ids.get(task.pickup_zone_id)):
                buckets[code][-1 - offset] += 1
        results = forecast_demand(buckets)
        for item in results:
            code = item["zone_id"]
            item["zone_name"] = zones[code].name
            session.add(MlForecast(zone_id=zones[code].id, horizon_min=item["horizon_min"],
                                   predicted_task_count=item["predicted_task_count"],
                                   model_version=item["model_version"]))
    return results
