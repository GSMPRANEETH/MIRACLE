# MIRACLE implementation checkpoint

_Last updated 2026-12-19 by Claude Code, continuing Codex's full-app work after Codex ran out of credits._

## Source of truth

`plan.md` is the fixed project specification. `arch.md` and `todo.md` define the approved full-app stack and contracts. The full app is developed under `backend/` and `frontend/`. The root-level first-review MVP (`miracle/`, `web/`, `warehouse.py`) is reference code only.

## Decisions the user confirmed on 2026-12-19

- **Allocate Agent scorer.** The arch.md §7 deterministic scorer picks the forklift, and the VRP solver only sequences that forklift's stops. If the forklift goes down, starts charging, becomes loaded or is walled in, the Monitor re-scores the task. arch.md writes `- battery_penalty`, but subtracting it would favour low batteries, so the penalty is added. See the docstring in `backend/app/nemo_agents/allocate_agent.py`.
- **File layout.** It matches arch.md §4 but keeps TypeScript (`.tsx`/`.ts`) instead of `.jsx`/`.js`.
- **Hardware integrations.** This WSL machine has no Docker, NVIDIA GPU or Omniverse Kit. cuOpt, Omniverse and Compose are built and covered by mocked tests, and the user verifies them on real hardware.
- **Gemini key.** The user adds `GEMINI_API_KEY` to `.env` themselves. Until then, parsing uses the regex fallback.

## Layout (arch.md §4)

- `backend/app/main.py`: app wiring, lifespan and the 250 ms tick loop. `runtime.py` holds the shared services and auth.
- `backend/app/routers/`: `chat`, `tasks`, `vehicles`, `sim` (includes `/ws/sim` and `/ws/mqtt`), `analytics`, `cv`, `ml`, `ros`.
- `backend/app/nemo_agents/`: one file per agent (`parse_`, `validate_`, `allocate_`, `optimize_`, `monitor_`, `simulate_agent.py`), plus `workflow.py`, `workflow.yml` and `state.py`.
- `backend/app/sim/`: `grid.py`, `astar.py`, `engine.py` (moved from `app/engine.py`), `canvas_renderer.py`, `omniverse_bridge.py`.
- `frontend/src/`: `api.ts`, `hooks/useWebSocket.ts`, `hooks/useMQTT.ts`, and `components/{WarehouseMap,ChatPanel,FleetPanel,TaskQueue,KpiBar,CVPanel,MLPanel}.tsx`.

## Verified

- **Backend tests.** `cd backend && .venv/bin/python -m unittest` runs 49 tests, all passing. They include every §12 file: parse, allocate, optimize, astar, cv, ml, ros, nemo_workflow and api. They also cover the engine (deadlock and analytics) and the renderers (simulate).
- **End-to-end demo script.** I ran it against a live offline server (`DEMO_MODE=1`, SQLite):
  - "Move 800 kg from A3 to Dock 2, urgent, avoid corridor C" goes through the real NeMo workflow, assigns FLT-03 (1000 kg, 87%) and plans with OR-Tools in about 0.16 s.
  - Multi-task queueing, `/sim/block`, CV detection and blocking, the ML forecast to a proactive task, ML anomaly to reopt, vehicle down to reallocation, and `/ros/topics` all work.
  - Overweight and unknown-zone requests return clear warnings or a 422.
- **Persistence.** I killed the server mid-delivery and restarted it on the same DB. Positions, paths, tasks and the clock resumed, and all tasks completed.
- **Migration.** An existing `fleet.db` gains `tasks.allocated_vehicle_id` in place (`db.upgrade`).
- **Dashboard.** `npm run build` passes. I checked the dashboard in headless Chrome against the live backend; it shows the allocation reason in the dispatch history.

## Fixed in this session

- **Deadlock.** A loaded forklift whose route was occupied by another forklift was held forever, because no event triggered a replan. The engine now retries after other forklifts move, every 2 s, with a slow 30 s retry as a fallback. Regression test: `test_engine.py`.
- **Analytics.** Savings were null once the queue drained, and the comparison set the FIFO baseline against the reserved-path distance. Now the solver distance (`plan.optimized_dist`) is compared on the same metric as the baseline, using the newest batch that had work.
- **Pinned forklift walled in by a blocked cell.** The scorer now requires an open path to the pickup.
- **Warning wording.** "Can't carry" and "can't reach" now produce different warnings.

## Not verified here (needs real hardware)

- `docker compose up -d` with Postgres, Mosquitto and rosbridge. The migration SQL is plain `ALTER TABLE ... ADD COLUMN` and should work on Postgres, but it is untested there.
- cuOpt on a GPU: `SOLVER=cuopt` falls back to OR-Tools when unavailable, and that fallback is tested.
- An Omniverse Kit stage: `SIM=omniverse` falls back to Canvas outside Kit. Prim creation and transforms are tested against a mocked `omni.usd`/`omni.kit.commands`.
- A live ROS 2 Humble runtime (mocked tests only).
- Live Gemini parsing, until the key is in `.env`. Structured output at temperature 0 and the fallback are tested with a mocked client.

## Next steps

1. Once `GEMINI_API_KEY` is in `.env`, run `/chat` without `DEMO_MODE` and check the 10 seed sentences from `seed.py`.
2. On a Docker machine, run `docker compose up -d`, check that all 5 services are healthy, then repeat the demo script.
3. Rehearse the arch.md §14 demo script and record the backup video (todo.md Phase 7).
4. Minor UI issues: overlapping map labels near CHARGE6/WP_EAST_NORTH, and the "Block corridor C" button floats below the map next to a stray "pickup" label.

## Rehearsal notes

- The review prompt that says to avoid corridor C already excludes it from the planned route. When rehearsing a visible reroute, close a lane the route actually uses.
- Blocking a dock's only access cell (for example (4,7) beside Dock 1) correctly leaves tasks for that dock queued.
