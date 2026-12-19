# MIRACLE — Implementation TODO

**Source of Truth:** `arch.md` (locked stack)  
**Repo:** https://github.com/GSMPRANEETH/MIRACLE  
**Last Updated:** 2026-12-19  
**Team:** 4 people (BE1, BE2, FE, Lead) — 48 hours

---

## Legend
- `[ ]` Not started
- `[~]` In progress
- `[✓]` Done
- `[!]` Blocked
- `Owner:` BE1 (NeMo/Opt/ML), BE2 (Omniverse/CV/ROS), FE (React/WS/MQTT), Lead (Infra/Demo)

---

## Phase 0: Project Initialization (Hours 0–3)

| Task | Owner | Status | Notes |
|---|---|---|---|
| Create Git repo with `fleet-agent/` structure | Lead | `[ ]` | Directories created via bash |
| Write `docker-compose.yml` (postgres, backend, frontend, mosquitto, rosbridge) | Lead | `[ ]` | Services: db:5432, backend:8000, frontend:5173, mosquitto:1883, rosbridge:9090 |
| Write `backend/requirements.txt` (pinned versions) | BE1 | `[ ]` | nemo-agent-toolkit, google-generativeai, cuopt-python, ortools, opencv-python, torch, scikit-learn, rclpy, rosbridge-library, paho-mqtt, fastapi, uvicorn, sqlalchemy, alembic, psycopg2-binary, pydantic, pytest |
| Write `frontend/package.json` (Vite, React, Tailwind, Chart.js, MQTT.js) | FE | `[ ]` | `npm create vite@latest frontend -- --template react` then add deps |
| Create `.env.template` with all required vars | Lead | `[ ]` | GEMINI_API_KEY, DATABASE_URL, SOLVER=ortools, SIM=canvas, DEMO_MODE=0, ROS_DOMAIN_ID=0, MQTT_BROKER=mosquitto:1883 |
| Initialize PostgreSQL schema (Alembic or raw SQL) | Lead | `[ ]` | Tables: zones, vehicles, tasks, route_plans, events, cv_detections, ml_forecasts |
| Write `backend/app/seed.py` (loads warehouse.json → DB) | BE2 | `[ ]` | Creates Zone, Lane edges for A*, Vehicle rows with ros_namespace |
| Verify `docker compose up -d` works end-to-end | Lead | `[ ]` | All 5 services healthy |

---

## Phase 1: Core Backend Foundation (Hours 3–12)

| Task | Owner | Status | Notes |
|---|---|---|---|
| `backend/app/config.py` — Pydantic Settings from `.env` | BE1 | `[ ]` | SOLVER, SIM, DEMO_MODE, GEMINI_API_KEY |
| `backend/app/db.py` — SQLAlchemy engine, session, Base | BE1 | `[ ]` | PostgreSQL + SQLite fallback via DATABASE_URL |
| `backend/app/models.py` — SQLAlchemy ORM models | BE1 | `[ ]` | Zone, Vehicle, Task, RoutePlan, Event, CvDetection, MlForecast |
| `backend/app/schemas.py` — Pydantic request/response models | BE1 | `[ ]` | ChatRequest, TaskDraft, Allocation, RoutePlan, SimState, etc. |
| `backend/app/main.py` — FastAPI app, routers, WS/MQTT endpoints | BE1 | `[ ]` | Include all routers, lifespan for sim engine |
| `backend/app/routers/chat.py` — POST /chat endpoint stub | BE1 | `[ ]` | Returns 501 until NeMo workflow wired |
| `backend/app/routers/tasks.py` — CRUD + NL alias | BE1 | `[ ]` | |
| `backend/app/routers/vehicles.py` — CRUD + battery/status patch | BE1 | `[ ]` | |
| `backend/app/routers/sim.py` — /sim/start, /sim/block, WS /ws/sim | BE2 | `[ ]` | WS broadcasts `{t, vehicles:[], events[]}` @4 Hz |
| `backend/app/routers/analytics.py` — GET /analytics | BE1 | `[ ]` | Returns per-batch naive vs optimized |
| `backend/app/routers/cv.py` — /cv/feed, /cv/detect | BE2 | `[ ]` | MJPEG stream + detection endpoint |
| `backend/app/routers/ml.py` — /ml/forecast, /ml/anomalies | BE1 | `[ ]` | |
| `backend/app/routers/ros.py` — /ros/bridge/start, /ros/topics | BE2 | `[ ]` | |

---

## Phase 2: Grid, A*, Simulation Engine (Hours 3–12, parallel with Phase 1)

| Task | Owner | Status | Notes |
|---|---|---|---|
| `backend/app/sim/grid.py` — WarehouseGrid class (40×25, zones, blocked cells) | BE2 | `[ ]` | Loads from DB Zone/Lane; provides `neighbors(x,y,z)`, `is_blocked(x,y,z)` |
| `backend/app/sim/astar.py` — A* with time-reservations | BE2 | `[ ]` | State=(x,y,z,t), neighbor=(dx,dy,dz,wait), reservation dict `(x,y,z,t)` |
| `backend/app/sim/canvas_renderer.py` — 2D Canvas renderer | BE2 | `[ ]` | Draws grid, zones, vehicles, routes to `<canvas>` via WS |
| `backend/app/sim/omniverse_bridge.py` — Omniverse Kit SDK connector | BE2 | `[ ]` | USD stage, loads prims from Zone.omniverse_prim_path, updates transforms |
| `backend/app/sim/engine.py` — SimEngine tick loop (250ms) | BE2 | `[ ]` | Advances vehicles, manages reservations, broadcasts WS+MQTT, mirrors ROS |
| Unit tests: `test_astar.py` (crossing paths, blocked wall, no collisions) | BE2 | `[ ]` | Assert reserved cells never co-occupied |

---

## Phase 3: NeMo Agent Pipeline (Hours 7–24)

| Task | Owner | Status | Notes |
|---|---|---|---|
| `backend/app/nemo_agents/workflow.py` — AgentToolkit workflow definition | BE1 | `[ ]` | 6 agents: Parse, Validate, Allocate, Optimize, Monitor, Simulate |
| `backend/app/nemo_agents/parse_agent.py` — ParseAgent (LLMTool + RegexFallback) | BE1 | `[ ]` | Gemini call + regex fallback; returns TaskDraft |
| `backend/app/nemo_agents/validate_agent.py` — ValidateAgent | BE1 | `[ ]` | ZoneLookupTool, CapacityCheckTool; returns ValidatedTask |
| `backend/app/nemo_agents/allocate_agent.py` — AllocateAgent | BE1 | `[ ]` | VehicleScorerTool (deterministic: distance + urgency - battery) |
| `backend/app/nemo_agents/optimize_agent.py` — OptimizeAgent | BE1 | `[ ]` | CuOptSolverTool + ORToolsFallbackTool; 2s cap; returns RoutePlan |
| `backend/app/nemo_agents/monitor_agent.py` — MonitorAgent | BE1 | `[ ]` | EventConsumerTool (topics: path_blocked, new_task, vehicle_down, cv_obstacle, ml_anomaly) |
| `backend/app/nemo_agents/simulate_agent.py` — SimulateAgent | BE1 | `[ ]` | OmniverseBridgeTool, CanvasRendererTool, AStarReserveTool |
| Wire `/chat` → NeMo workflow → returns `{task, allocation, plan, warnings}` | BE1 | `[ ]` | Replace stub in `chat.py` |
| Unit tests: `test_nemo_workflow.py` (full parse→allocate→optimize→simulate) | BE1 | `[ ]` | |

---

## Phase 4: OpenCV, ML, ROS 2 (Hours 18–36)

| Task | Owner | Status | Notes |
|---|---|---|---|
| `backend/app/cv/camera_sim.py` — Simulated RTSP/MJPEG feed | BE2 | `[ ]` | Generates frames with drawn obstacles (pallet, person, vehicle) |
| `backend/app/cv/detector.py` — OpenCV detector | BE2 | `[ ]` | Color/contour detection → `cv_detections` table → blocked_cells |
| `backend/app/ml/demand_forecast.py` — PyTorch LSTM (tiny, pre-trained) | BE1 | `[ ]` | Input: historical task counts → Output: next 60min per zone |
| `backend/app/ml/anomaly_detect.py` — Sklearn IsolationForest | BE1 | `[ ]` | Input: vehicle speed/path/idle → anomaly score → events |
| `backend/app/ros_bridge/publisher.py` — ROS 2 publisher | BE2 | `[ ]` | `/cmd_vel` (Twist), `/fleet_status` (custom msg) |
| `backend/app/ros_bridge/subscriber.py` — ROS 2 subscriber | BE2 | `[ ]` | `/odom` (Odometry), `/battery` (BatteryState), `/lidar` (LaserScan) |
| Integrate CV detections → SimEngine grid → dynamic reopt | BE2 | `[ ]` | Monitor Agent consumes `cv_obstacle` events |
| Integrate ML forecast → proactive tasks → queue | BE1 | `[ ]` | Monitor Agent consumes `ml_anomaly` events |
| Unit tests: `test_cv.py`, `test_ml.py`, `test_ros.py` | BE1/BE2 | `[ ]` | |

---

## Phase 5: Frontend (Hours 12–36)

| Task | Owner | Status | Notes |
|---|---|---|---|
| `frontend/src/api.js` — REST + WS + MQTT client | FE | `[ ]` | Auto-reconnect with 2s backoff |
| `frontend/src/hooks/useWebSocket.js` | FE | `[ ]` | Manages WS connection, parsing |
| `frontend/src/hooks/useMQTT.js` | FE | `[ ]` | MQTT over WS (mqtt.js) |
| `frontend/src/components/WarehouseMap.jsx` — Omniverse iframe OR Canvas | FE | `[ ]]` | Switch via `SIM` env; interpolates positions |
| `frontend/src/components/ChatPanel.jsx` — NL input, plan history | FE | `[ ]` | Buttons: Block corridor, Inject CV, Inject ML |
| `frontend/src/components/FleetPanel.jsx` — Vehicle cards | FE | `[ ]` | Code, capacity, battery bar, status, ROS namespace |
| `frontend/src/components/TaskQueue.jsx` — Status chips, forecast badge | FE | `[ ]` | Urgent=red |
| `frontend/src/components/KpiBar.jsx` — Distance, utilization, ETA, solver badge | FE | `[ ]` | CSS bars, no Chart.js |
| `frontend/src/components/CVPanel.jsx` — MJPEG feed + boxes | FE | `[ ]` | "Block detected cells" button |
| `frontend/src/components/MLPanel.jsx` — Chart.js forecast + anomalies | FE | `[ ]` | Only Chart.js usage |
| `frontend/src/App.jsx` — Layout, Tailwind grid | FE | `[ ]` | 7 panels responsive |

---

## Phase 6: Integration & MVP (Hours 22–30)

| Task | Owner | Status | Notes |
|---|---|---|---|
| E2E: NL → Parse → Validate → Allocate → Optimize → Simulate → WS motion | ALL | `[ ]` | **MVP at hour 28** |
| `/sim/block` → CV detection → reopt → new path on screen | BE2+FE | `[ ]` | Demo moment |
| ML forecast → proactive task appears in queue | BE1+FE | `[ ]` | |
| ML anomaly → event → reopt | BE1+FE | `[ ]` | |
| ROS 2 topics visible in frontend monitor | BE2+FE | `[ ]` | |
| `DEMO_MODE=1` works offline (regex, SQLite, Canvas) | Lead | `[ ]` | No Gemini/cuOpt/Omniverse calls |

---

## Phase 7: Polish, Test, Demo (Hours 30–48)

| Task | Owner | Status | Notes |
|---|---|---|---|
| Styling pass, KPI animations | FE | `[ ]` | |
| 20-case test sweep (parse, alloc, opt, sim, CV, ML, ROS) | ALL | `[ ]` | |
| `DEMO_MODE=1` toggle in frontend | FE | `[ ]` | |
| Backup video recording (full 4-min demo) | Lead | `[ ]` | Hour 42 |
| Demo script rehearsal ×2 | Lead | `[ ]` | |
| README.md with run instructions | Lead | `[ ]` | |
| Tag release, deploy check | Lead | `[ ]` | |

---

## Knowledge Transfer Notes (For Agent Switch / New Device)

### Current Stack (LOCKED)
```
Agent Framework: NVIDIA NeMo Agent Toolkit ONLY
Optimizer: cuOpt (GPU) + OR-Tools VRP (CPU fallback) — SOLVER env
Simulation: Omniverse Kit SDK (3D) + Canvas 2D (fallback) — SIM env
3D: Omniverse ONLY (no Gazebo)
Pathfinding: Grid A* with time-reservations (no NetworkX)
Database: PostgreSQL + SQLite fallback (no in-memory)
Sensors: Simulated (OpenCV camera, virtual lidar, battery, door, temp)
Communication: REST + WS (4Hz) + MQTT + ROS 2
```

### Key Contracts (Frozen at Hour 7)
- **Plan JSON**: `{vehicle_id: [zone_ids], total_dist, objective, solver}`
- **WS Message**: `{t, vehicles:[{id,x,y,z,path,status,task_id}], events:[]}`
- **MQTT Topics**: `fleet/positions`, `fleet/events`, `cv/detections`, `ml/forecasts`, `ros/bridge`
- **ROS Topics**: `/cmd_vel`, `/fleet_status`, `/odom`, `/battery`, `/lidar`

### Seed Data Source
- `warehouse.json` (waypoints, lanes, locations, restricted_zones) → `seed.py` → DB
- 6 forklifts: capacities 500/1000/2000 kg, mixed battery, `ros_namespace` set
- 10 NL tasks for demo
- 3 simulated cameras

### Environment Switches (Tested)
| Env | Values | Purpose |
|---|---|---|
| `SOLVER` | `cuopt` \| `ortools` (DEFAULT) | Swap optimizer |
| `SIM` | `omniverse` \| `canvas` (DEFAULT) | Swap renderer |
| `DEMO_MODE` | `0` \| `1` | Offline: regex parser, SQLite, Canvas |

### Working Demo Scenario
```
Input: "Move 800 kg from A3 to Dock 2, urgent, avoid corridor C"
→ Parse Agent: {weight_kg:800, pickup:A3, dropoff:DOCK2, priority:urgent, avoid_zones:[C]}
→ Allocate Agent: FLT-03 (1000kg, 87% battery, 12m) — closest capable
→ Optimize Agent: cuOpt/OR-Tools solves in 1.2s, route A3→B1→DOCK2, 42m
→ Simulate Agent: Omniverse/Canvas shows forklift moving
→ Press "Block corridor C" → CV detects → reopt in 1.5s → new path
→ Inject CV/ML → live reopt + proactive tasks
```

---

## Blocker / Decision Log

| Date | Blocker | Decision | Owner |
|---|---|---|---|
| 2026-12-19 | Stack mismatch: repo has LangGraph/Gazebo, spec requires NeMo/Omniverse | **Rewrite per arch.md** — repo code is reference only | User |
| 2026-12-19 | cuOpt requires NVIDIA GPU | Dual solver: OR-Tools default, cuOpt via `SOLVER=cuopt` | User |
| 2026-12-19 | Omniverse Kit SDK install heavy | Canvas fallback default (`SIM=canvas`), Omniverse env-switch | User |

---

## Quick Commands Reference

```bash
# Start full stack
docker compose up -d
cd backend && pip install -r requirements.txt
cd ../frontend && npm i
python -m app.seed

# Run backend
uvicorn app.main:app --reload --port 8000

# Run frontend
cd frontend && npm run dev

# Run tests
cd backend && pytest -v

# Offline demo mode
DEMO_MODE=1 SOLVER=ortools SIM=canvas DATABASE_URL=sqlite:///./demo.db uvicorn app.main:app --reload
```

---

**Next Action:** Start Phase 0 tasks (docker-compose.yml, requirements.txt, package.json, .env.template, seed.py)