# MIRACLE — Route Optimization Agent for Intelligent Fleet Management

**Architecture Document** — Hackathon Implementation Blueprint

---

## 1. Project Overview

MIRACLE is an **Agentic AI-powered fleet management system** for warehouses and manufacturing facilities. Operators provide transportation instructions in natural language ("Move 800 kg from A3 to Dock 2, urgent, avoid corridor C"). A multi-agent pipeline parses the request, allocates a capable forklift, solves a Vehicle Routing Problem (VRP), and animates the fleet in a 3D/2D simulation with live re-optimization on path blockage or new requests.

**Core Loop (must work end-to-end):**
```
NL Input → NeMo Parse Agent → Validate Agent → Allocate Agent → Optimize Agent (cuOpt/OR-Tools)
    → Simulate Agent (Omniverse/Canvas) → WS+MQTT → Dashboard
         ↑___________ Monitor Agent (reopt on events) ___________|
```

---

## 2. Technology Stack — LOCKED (Per User Directives)

| Technology | Role | Priority | Lock Status |
|---|---|---|---|
| **React.js + Tailwind CSS** | 7-panel operator dashboard (Map, Chat, Fleet, Queue, KPI, CV, ML) | P0 | ✅ LOCKED |
| **Python + FastAPI** | Backbone: REST, WebSocket (4 Hz), MQTT bridge, NeMo workflow host, sim tick loop | P0 | ✅ LOCKED |
| **NVIDIA NeMo Agent Toolkit** | **ONLY agent framework** — 6-agent workflow (Parse, Validate, Allocate, Optimize, Monitor, Simulate) | P0 | ✅ LOCKED — NO LangGraph |
| **Gemini (LLM)** | Single call: NL → structured JSON `{weight_kg, pickup, dropoff, priority, deadline_min, avoid_zones[]}` | P0 | ✅ LOCKED |
| **cuOpt (primary)** | GPU VRP solver: capacity, time windows, priorities | P0 | ✅ LOCKED — `SOLVER=cuopt` env |
| **Google OR-Tools (fallback)** | CPU VRP solver (DEFAULT, always works) — same formulation, 2s cap | P0 | ✅ LOCKED — `SOLVER=ortools` DEFAULT |
| **Omniverse Kit SDK** | **ONLY 3D** — USD stage, warehouse prims, forklift assets, kinematic transforms | P0 | ✅ LOCKED — NO Gazebo |
| **Canvas 2D (fallback)** | 2D renderer — identical grid logic, draws to `<canvas>` via WS | P0 | ✅ LOCKED — `SIM=canvas` DEFAULT |
| **ROS 2 Humble** | Bridge to physical AMRs: pub `/cmd_vel`, `/fleet_status`; sub `/odom`, `/battery`, `/lidar` | P1 | ✅ LOCKED |
| **OpenCV** | Simulated RTSP → obstacle detection → blocked cells → sim grid → dynamic reopt | P1 | ✅ LOCKED |
| **PyTorch** | Tiny pre-trained LSTM: demand forecast → proactive reposition tasks | P1 | ✅ LOCKED |
| **Scikit-learn** | Pre-trained IsolationForest: route deviation anomaly → reopt event | P1 | ✅ LOCKED |
| **REST + WebSockets + MQTT** | REST: CRUD+chat; WS: live positions (4 Hz); MQTT: ROS bridge + IoT sensors | P0 | ✅ LOCKED |
| **PostgreSQL** | Zones, vehicles, tasks, plans, events, CV detections, ML forecasts (SQLite fallback) | P0 | ✅ LOCKED |
| **Docker + Cloud** | Compose: postgres, backend, frontend, mosquitto, rosbridge; cloud-ready images | P0 | ✅ LOCKED |

**Stack Decisions Finalized:**
- ❌ **NO LangGraph** — NeMo Agent Toolkit only
- ❌ **NO Gazebo** — Omniverse Kit SDK only (Canvas fallback)
- ❌ **NO NetworkX** — Grid A* with time-reservations
- ❌ **NO OR-Tools CP-SAT** — OR-Tools VRP / cuOpt
- ❌ **NO in-memory state** — PostgreSQL + SQLite fallback
- ✅ All 12 technologies from §26.4 used with concrete role
- ✅ Each has ≤2h integration slot in roadmap
- ✅ Env switches: `SOLVER=cuopt|ortools`, `SIM=omniverse|canvas`, `DEMO_MODE=0|1`

---

## 3. System Architecture

```mermaid
graph LR
  U[Operator] -->|chat / dashboard| FE["React + Tailwind<br/>(Vite)"]
  FE <-->|REST + WS + MQTT| API["FastAPI<br/>+ NeMo AgentToolkit"]
  API --> NEMO["NeMo Workflow<br/>6 Agents"]
  subgraph NEMO [Multi-Agent Pipeline]
    PA[Parse Agent] --> VA[Validate Agent] --> AA[Allocate Agent]
    AA --> OA[Optimize Agent] --> MA[Monitor Agent]
    MA --> OA
    SA[Simulate Agent] -.-> OA
  end
  PA -.->|Gemini| LLM[Gemini LLM]
  OA --> SOLVER["cuOpt (GPU)<br/>OR-Tools (CPU)"]
  SA --> SIM["Omniverse Kit SDK<br/>(3D) / Canvas (2D)"]
  SIM <-->|WS positions| FE
  SIM --> CV["OpenCV<br/>Obstacle Detection"]
  SIM --> ML["PyTorch LSTM<br/>Sklearn IsoForest"]
  SIM --> ROS["ROS 2 Humble<br/>rclpy + rosbridge"]
  ROS <-->|/cmd_vel, /odom, /battery| AMR[Physical AMRs<br/>(Future)]
  API --> MQTT["Mosquitto<br/>IoT Sensors"]
  API --> DB[(PostgreSQL)]
```

**Data Flow:**
1. `/chat` → NeMo workflow (parse→validate→allocate→optimize, <3s) → returns plan
2. **Simulate Agent** animates in Omniverse/Canvas, pushes positions via WS + MQTT
3. **OpenCV** processes simulated camera feed → `cv_detections` → blocked cells → sim grid
4. **PyTorch/Sklearn** forecast demand + detect anomalies → proactive tasks + events
5. **ROS 2 bridge** mirrors sim state to `/odom`, `/battery` topics for future AMR integration
6. Events (`path_blocked`, `new_task`, `vehicle_down`, `cv_obstacle`, `ml_anomaly`) → Monitor Agent → re-optimize

---

## 4. Folder Structure

```
fleet-agent/
├── docker-compose.yml          # postgres + backend + frontend + mosquitto + rosbridge
├── backend/
│   ├── requirements.txt        # fastapi, nemo-agent-toolkit, google-generativeai
│   │                           # cuopt-python, ortools, opencv-python
│   │                           # torch, scikit-learn, rclpy, rosbridge-library
│   │                           # pydantic, pytest, paho-mqtt
│   ├── app/
│   │   ├── main.py             # FastAPI app, routers, WS + MQTT endpoints
│   │   ├── config.py           # env vars (SOLVER, SIM, DEMO_MODE)
│   │   ├── db.py               # engine, session
│   │   ├── models.py           # SQLAlchemy models
│   │   ├── schemas.py          # Pydantic I/O
│   │   ├── nemo_agents/
│   │   │   ├── workflow.py     # NeMo AgentToolkit workflow definition
│   │   │   ├── parse_agent.py  # LLMTool + regex fallback
│   │   │   ├── validate_agent.py
│   │   │   ├── allocate_agent.py
│   │   │   ├── optimize_agent.py   # cuOpt/OR-Tools wrapper
│   │   │   ├── monitor_agent.py    # events → reopt
│   │   │   └── simulate_agent.py   # Omniverse/Canvas bridge
│   │   ├── sim/
│   │   │   ├── grid.py         # warehouse map, zones, blocked cells (shared)
│   │   │   ├── astar.py        # A* with time reservations
│   │   │   ├── omniverse_bridge.py   # Omniverse Kit SDK connector
│   │   │   ├── canvas_renderer.py    # 2D Canvas fallback
│   │   │   └── engine.py       # tick loop, WS + MQTT broadcaster
│   │   ├── cv/
│   │   │   ├── detector.py     # OpenCV zone/obstacle detection from RTSP
│   │   │   └── camera_sim.py   # simulated RTSP feed for demo
│   │   ├── ml/
│   │   │   ├── demand_forecast.py    # PyTorch LSTM (tiny, pre-trained)
│   │   │   └── anomaly_detect.py     # Sklearn IsolationForest
│   │   ├── ros_bridge/
│   │   │   ├── publisher.py    # /cmd_vel, /fleet_status
│   │   │   └── subscriber.py   # /odom, /battery, /lidar
│   │   ├── routers/
│   │   │   ├── chat.py tasks.py vehicles.py sim.py analytics.py cv.py ml.py
│   │   └── seed.py             # warehouse + fleet seed data
│   └── tests/
│       ├── test_allocate.py test_optimize.py test_astar.py test_api.py
│       ├── test_cv.py test_ml.py test_ros.py test_nemo_workflow.py
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── api.js              # REST + WS + MQTT client
│   │   ├── components/
│   │   │   ├── WarehouseMap.jsx    # Omniverse iframe OR Canvas renderer
│   │   │   ├── ChatPanel.jsx       # NL input + plan responses
│   │   │   ├── FleetPanel.jsx      # vehicles, battery, status, ROS namespace
│   │   │   ├── TaskQueue.jsx
│   │   │   ├── KpiBar.jsx          # distance, utilization, ETA, solver badge
│   │   │   ├── CVPanel.jsx         # camera feed + detected obstacles
│   │   │   └── MLPanel.jsx         # demand forecast + anomalies
│   │   └── hooks/
│   │       ├── useWebSocket.js
│   │       └── useMQTT.js
└── docs/
    ├── demo-script.md
    └── arch.md                 # this file
```

---

## 5. Database Schema

```sql
CREATE TABLE zones (
  id SERIAL PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,          -- 'A3', 'DOCK2', 'CHARGE1'
  x INT NOT NULL, y INT NOT NULL,     -- grid coords (2D) + z for Omniverse
  z INT DEFAULT 0,
  kind TEXT NOT NULL,                 -- storage|dock|charging|restricted
  blocked BOOLEAN DEFAULT FALSE,
  omniverse_prim_path TEXT            -- USD prim reference for 3D
);

CREATE TABLE vehicles (
  id SERIAL PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,          -- 'FLT-01'
  capacity_kg INT NOT NULL,
  battery_pct INT DEFAULT 100,
  status TEXT DEFAULT 'idle',         -- idle|en_route|charging|down|sim
  zone_id INT REFERENCES zones(id),
  ros_namespace TEXT,                 -- e.g., 'forklift_01' for ROS 2 topics
  max_speed_mps REAL DEFAULT 1.5
);

CREATE TABLE tasks (
  id SERIAL PRIMARY KEY,
  raw_text TEXT NOT NULL,
  weight_kg INT NOT NULL,
  pickup_zone_id INT REFERENCES zones(id),
  dropoff_zone_id INT REFERENCES zones(id),
  priority TEXT DEFAULT 'normal',     -- normal|high|urgent
  deadline_min INT,                   -- nullable
  avoid_zones TEXT[],                 -- from NL ("avoid north corridor")
  status TEXT DEFAULT 'queued',       -- queued|assigned|in_progress|done|failed
  vehicle_id INT REFERENCES vehicles(id),
  created_at TIMESTAMPTZ DEFAULT now(),
  forecast_demand_score REAL          -- from PyTorch LSTM
);

CREATE TABLE route_plans (
  id SERIAL PRIMARY KEY,
  batch_id UUID NOT NULL,             -- one solve = one batch
  solver TEXT NOT NULL,               -- 'cuopt'|'ortools'
  plan JSONB NOT NULL,                -- {vehicle_id: [zone ids...], total_dist, objective}
  baseline_dist INT,                  -- naive (FIFO, nearest-vehicle) distance for comparison
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE events (
  id BIGSERIAL PRIMARY KEY,
  ts TIMESTAMPTZ DEFAULT now(),
  kind TEXT NOT NULL,                 -- path_blocked|reopt|assignment|delivery|cv_obstacle|ml_anomaly
  payload JSONB
);

CREATE TABLE cv_detections (
  id BIGSERIAL PRIMARY KEY,
  ts TIMESTAMPTZ DEFAULT now(),
  camera_id TEXT,
  zone_name TEXT,
  obstacle_type TEXT,                 -- pallet|person|vehicle|debris
  bbox JSONB,                         -- [x,y,w,h] normalized
  confidence REAL,
  blocked_cells INT[]                 -- grid cells to block
);

CREATE TABLE ml_forecasts (
  id BIGSERIAL PRIMARY KEY,
  ts TIMESTAMPTZ DEFAULT now(),
  horizon_min INT,
  zone_id INT REFERENCES zones(id),
  predicted_task_count INT,
  model_version TEXT
);

CREATE INDEX idx_tasks_status ON tasks(status);
CREATE INDEX idx_events_ts ON events(ts);
CREATE INDEX idx_cv_ts ON cv_detections(ts);
```

**Seed data** (`seed.py`): 40×25 grid, ~20 zones (aisles A–D, 2 docks, charging bay, 1 restricted), 6 forklifts (500/1000/2000 kg, mixed battery, `ros_namespace` set), 10 NL tasks, 3 simulated cameras.

---

## 6. API Contract

| Method | Path | Purpose |
|---|---|---|
| POST | `/chat` | NL → NeMo workflow → `{task, allocation, plan, warnings[]}` |
| GET/POST | `/tasks` | CRUD; POST accepts raw NL |
| PATCH | `/tasks/{id}` | Cancel → frees vehicle, triggers reopt |
| GET/POST | `/vehicles` | CRUD; PATCH battery/status for demo |
| POST | `/sim/start` | Start tick loop (Omniverse or Canvas) |
| POST | `/sim/block` | Block cells → triggers live reopt |
| GET | `/analytics` | Per-batch: `{naive_dist, optimized_dist, savings_pct, utilization, solver}` |
| WS | `/ws/sim` | Server→client: `{t, vehicles:[{id,x,y,z,path,status,task_id}], events[]}` @4 Hz |
| GET | `/cv/feed/{camera_id}` | MJPEG stream (simulated RTSP) |
| POST | `/cv/detect` | OpenCV detection → `{detections[], blocked_cells[]}` |
| GET | `/ml/forecast` | PyTorch LSTM demand forecast |
| GET | `/ml/anomalies` | Sklearn IsolationForest anomalies |
| POST | `/ros/bridge/start` | Start ROS 2 pub/sub |
| GET | `/ros/topics` | Topic introspection |
| WS | `/ws/mqtt` | IoT sensor events (battery, door, temperature) |

**Auth:** `X-API-Key` header (demo: static key in `.env`).  
**Idempotency:** `/chat` dedupes identical text within 60s.  
**Concurrency:** Allocate uses `SELECT ... FOR UPDATE` on vehicle row.

---

## 7. NeMo Agent Pipeline (6 Agents)

```python
# nemo_agents/workflow.py
from nemo_agent_toolkit import Agent, AgentToolkit

class ParseAgent(Agent):
    name = "parse"
    tools = [LLMTool(model="gemini", schema=TaskSchema), RegexFallbackTool()]
    def run(self, raw_text: str) -> TaskDraft: ...

class ValidateAgent(Agent):
    name = "validate"
    tools = [ZoneLookupTool(), CapacityCheckTool()]
    def run(self, draft: TaskDraft) -> ValidatedTask: ...

class AllocateAgent(Agent):
    name = "allocate"
    tools = [VehicleScorerTool()]  # deterministic
    def run(self, task: ValidatedTask) -> Allocation: ...

class OptimizeAgent(Agent):
    name = "optimize"
    tools = [CuOptSolverTool(), ORToolsFallbackTool()]
    def run(self, pending: list[Allocation]) -> RoutePlan: ...

class MonitorAgent(Agent):
    name = "monitor"
    tools = [EventConsumerTool(topics=["path_blocked","new_task","vehicle_down","cv_obstacle","ml_anomaly"])]
    def run(self, events: list[Event]) -> ReoptTrigger: ...

class SimulateAgent(Agent):
    name = "simulate"
    tools = [OmniverseBridgeTool(), CanvasRendererTool(), AStarReserveTool()]
    def run(self, plan: RoutePlan) -> SimState: ...

workflow = AgentToolkit(
    agents=[ParseAgent(), ValidateAgent(), AllocateAgent(), OptimizeAgent(), MonitorAgent(), SimulateAgent()],
    flow="parse → validate → allocate → optimize ↔ monitor; simulate ← optimize"
)
```

### Parse Agent
- **LLMTool**: Gemini, strict JSON schema, `temperature=0`
- **RegexFallbackTool**: ~20 lines, offline demo mode
```json
{"weight_kg": 0, "pickup": "", "dropoff": "", "priority": "normal|high|urgent",
 "deadline_min": null, "avoid_zones": []}
```

### Allocate Agent (deterministic, explainable)
```
candidates = vehicles where capacity_kg >= weight and status in (idle, en_route, sim)
score(v) = manhattan_dist(v, pickup) + urgency_bonus(priority) - battery_penalty(v)
pick min-score; if none → warning, task stays queued
```
Demo: "closest capable vehicle, urgent gets priority, low battery deprioritized."

### Optimize Agent (dual solver)
- **CuOptSolverTool**: `cuopt.routing.DataModel + SolverSettings(time_limit=2)`
- **ORToolsFallbackTool**: Same VRP formulation, 2s cap
- Solver selected by `SOLVER=cuopt|ortools` env var
- Baseline (naive greedy) computed in same call for analytics

---

## 8. Simulation Engine (Omniverse + Canvas Dual Backend)

**Simulate Agent** drives both. Grid = `zones` + blocked cells (DB + CV detections). Per tick (250 ms):

1. Each en-route vehicle advances along A* path (1 cell/tick; fast=2)
2. **Time-reservation**: future path → `reserved[(x,y,z,t)]`; conflict → lower-priority re-runs A* with *wait* — real collision/congestion detection
3. `POST /sim/block` → blocked cells → affected vehicles reroute → Monitor Agent triggers full VRP re-solve
4. Broadcast positions via **WS + MQTT**; mirror to **ROS 2** (`/odom`, `/fleet_status`)
5. **OpenCV** processes simulated RTSP → `cv_detections` → blocked cells
6. **PyTorch LSTM** forecasts demand → proactive reposition tasks
7. **Sklearn IsolationForest** flags route deviations → events

**Omniverse path (primary):** USD stage, warehouse prims, forklift assets. `omniverse_bridge.py` uses `omni.kit.commands` + `omni.usd` to update prim transforms (kinematic, no physics).

**Canvas 2D fallback:** `canvas_renderer.py` — same grid logic, draws to `<canvas>` via WS. `SIM=canvas` default.

**A* with wait-support:** state = `(x,y,z,t)`, neighbor = `(dx,dy,dz,wait)`. Collision = cell+time reserved. ~80 lines shared.

---

## 9. Frontend (7 Components, Tailwind Grid)

| Component | Data Source | Key Features |
|---|---|---|
| **WarehouseMap** | WS + MQTT | Omniverse iframe OR Canvas; zones, vehicles, routes, blocked cells, CV obstacles |
| **ChatPanel** | REST + WS | NL input, plan history, "Block corridor", "Inject CV/ML" buttons |
| **FleetPanel** | REST + WS | Code, capacity, battery bar, status, current task, ROS namespace |
| **TaskQueue** | REST + WS | Status chips, urgent=red, forecast score badge |
| **KpiBar** | REST + WS | Distance (plan vs naive), active vehicles, deliveries, avg ETA, solver badge |
| **CVPanel** | WS + MJPEG | Camera feed, bounding boxes + confidence, "Block detected cells" |
| **MLPanel** | REST | Chart.js forecast (60 min/zone), anomaly list |

No router, no state library. WS/MQTT reconnect with 2s backoff.

---

## 10. Priority & Cut Plan

| P | Items |
|---|---|
| **P0** | Warehouse env, Fleet CRUD, NL interface, Constraint extraction, **NeMo 6-agent pipeline**, Task allocation, **cuOpt/OR-Tools routing**, **Omniverse/Canvas sim**, Dashboard, **REST+WS+MQTT**, PostgreSQL, Docker |
| **P1** | Dynamic reopt, Collision/congestion, Sim validation, Analytics, **OpenCV obstacle detection**, **PyTorch/Sklearn forecasting+anomaly**, **ROS 2 bridge** |
| **P2** | Battery drain/charging, Deadline time-windows, Omniverse polish |
| **P3** | Physical AMRs, cuOpt multi-GPU, Advanced CV, ML retraining |

**Cut order:** P2 → P1 (ROS 2 last) → P1 (ML anomaly) → P1 (CV obstacle) → **never cut P1 reopt + collision (demo moment)**.

**MVP checkpoint: hour 28** — NL → NeMo parse → allocate → cuOpt/OR-Tools → Omniverse/Canvas moving forklift.

---

## 11. 48-Hour Roadmap (4 People)

| Hrs | BE1 (Agents/Opt/ML) | BE2 (Sim/CV/ROS) | FE (React/WS/MQTT) | Lead (Infra/Demo) |
|---|---|---|---|---|
| 0–3 | Repo, venv, FastAPI, Docker Compose | Grid + A* prototype (`grid.py`) | Vite + Tailwind scaffold | Schema + seed + `.env` template |
| 3–7 | **Parse Agent** (Gemini + fallback), `/chat` | Tick loop + **WS + MQTT** broadcaster | **WarehouseMap** (Canvas) | API contracts frozen, 10 NL tasks |
| 7–12 | **Validate + Allocate Agents** (tested) | **Time-reservation A***, reroute, `/sim/block` | WS/MQTT hooks, Chat+Fleet | Allocate/A* tests green |
| 12–18 | **Optimize Agent**: OR-Tools (2s cap) | **Omniverse stub** + **CanvasRenderer** | TaskQueue, KpiBar, solver badge | Optimize tests, Canvas↔Omniverse parity |
| 18–24 | **NeMo workflow wiring** (6 agents) | **OpenCV detector** (RTSP → blocked cells) | **CVPanel** (MJPEG + boxes) | E2E: chat → parse → allocate → optimize → sim |
| 24–30 | **cuOpt** (env switch), **PyTorch LSTM**, **Sklearn IsoForest** | **ROS 2 bridge** (`rclpy` pub/sub) | **MLPanel** (forecast + anomalies) | **MVP at hour 28** |
| 30–36 | Reopt polish, ML→proactive tasks | CV→sim→dynamic reopt, Omniverse assets | Styling, KPI animations | 20-case test sweep |
| 36–42 | Buffer, `DEMO_MODE=1` | Buffer, Omniverse lighting | Demo-mode toggle, backup video | Demo script + rehearsal ×2 |
| 42–48 | Freeze, README, deploy, tag | | | Presentation |

**24h version:** Drop P2, drop P1 ML anomaly, drop P1 ROS 2 (keep pub only), seed 6 tasks, Canvas-only, rehearsal ×1.

**Parallel after hour 12:** BE1 (agents/ML) and BE2 (sim/CV/ROS) share only `grid.py` + WS/MQTT message shape (fixed at hour 7).

---

## 12. Testing Strategy

| Test File | Coverage |
|---|---|
| `test_parse.py` | 10 seed sentences → expected tasks (Gemini + regex fallback) |
| `test_allocate.py` | No capable vehicle → warning; tie-break determinism; battery penalty |
| `test_optimize.py` | 3 vehicles/6 tasks: distance ≤ baseline; urgent assigned; capacity OK; **both solvers** |
| `test_astar.py` | Crossing paths → wait; blocked wall → reroute; reserved cells never co-occupied |
| `test_cv.py` | Simulated RTSP → detections → correct `blocked_cells`; confidence threshold |
| `test_ml.py` | LSTM forecast shape/range; IsoForest anomaly on injected deviation |
| `test_ros.py` | Pub `/cmd_vel`, `/fleet_status`; sub `/odom`, `/battery` (mocked) |
| `test_nemo_workflow.py` | Full workflow parse→validate→allocate→optimize→simulate returns valid `RoutePlan` |
| `test_api.py` | All endpoints 200 + schema; WS/MQTT message shape contract |

**Edge cases wired in:** overweight task, unknown zone, impossible deadline, vehicle down mid-route, CV false positive, ML forecast spike, ROS bridge down.

**Pre-demo sweep (30 min):** all unit tests + 5 scripted e2e scenarios.

---

## 13. Deployment & Fallbacks

**docker-compose.yml** services: `postgres`, `backend`, `frontend`, `mosquitto`, `rosbridge` (port 9090).

```bash
docker compose up -d
cd backend && pip install -r requirements.txt
cd ../frontend && npm i
python -m app.seed
```

**Environment (`.env`):**
```
GEMINI_API_KEY=...
DATABASE_URL=postgresql://user:pass@localhost:5432/fleet
SOLVER=ortools          # cuopt if NVIDIA GPU + cuopt-python
SIM=canvas              # omniverse if Omniverse Kit SDK installed
DEMO_MODE=0             # 1 = regex parser, SQLite, Canvas, no external calls
ROS_DOMAIN_ID=0
MQTT_BROKER=mosquitto:1883
```

**Fallbacks (rehearsed):**
1. Internet dies → `DEMO_MODE=1` (regex, SQLite, Canvas, no Gemini/cuOpt/Omniverse)
2. Docker fails → `DATABASE_URL=sqlite:///./demo.db`, native `uvicorn` + `npm run dev`
3. No GPU → `SOLVER=ortools`, `SIM=canvas` (default)
4. Omniverse fails → `SIM=canvas` (2D parity guaranteed)
5. Projector dies → backup video at hour 42

---

## 14. Demo Script (4 Minutes)

1. **Problem (30s):** "6 forklifts, 30 requests/hour. Dispatchers guess → empty runs, congestion, late urgent deliveries."
2. **Core Loop (90s):** Type *"Move 800 kg from A3 to Dock 2, urgent, avoid corridor C"* → Parse Agent JSON → Allocate Agent "FLT-03 (1000kg, 87% battery, 12m)" → Optimize Agent **cuOpt** (1.2s, 42m route) → Simulate Agent **Omniverse/Canvas** live motion
3. **Multi-Task + KPIs (30s):** Queue 4 more → vehicles share work → KpiBar shows measured savings (e.g., "23% less travel")
4. **Dynamic Reopt (30s):** Press **"Block corridor C"** → CV detects → reroute → reopt in 1.5s → new path
5. **CV + ML + ROS (30s):** "Inject CV obstacle" → camera shows pallet → OpenCV detects → reopt; "Inject ML anomaly" → IsolationForest flags FLT-01 → proactive task; ROS monitor shows live topics
6. **Numbers (15s):** `/analytics` — measured savings, solver used, labeled as simulation
7. **Close (15s):** Architecture — NeMo 6-agent, dual solver, dual sim, CV/ML/ROS integrated. Original: NL→reopt loop with time-reserved pathfinding. Reused: cuOpt/OR-Tools, Omniverse/Canvas, OpenCV, PyTorch/Sklearn, ROS 2. Roadmap: physical AMRs via same ROS topics.

---

## 15. Risk Management

| Risk | Likelihood | Mitigation |
|---|---|---|
| Gemini rate limit | M | `DEMO_MODE=1` forces regex parser |
| cuOpt unavailable | M | `SOLVER=ortools` default; cuOpt = env switch |
| Omniverse install fails | M | `SIM=canvas` default; Omniverse = env switch |
| Solver unexpected behavior | L | 2s cap + dropable disjunctions |
| OpenCV false positives | M | Confidence 0.7 + manual confirm button |
| ML model load fails | L | Tiny bundled models; graceful degradation |
| ROS 2 crashes sim | L | Separate thread; sim continues, warning logged |
| WS/MQTT desync | M | Client interpolates, 2s backoff |
| Integration blowup (hr 24–30) | **H** | Contracts frozen at hr 7; FE mocks from hr 12 |
| Laptop/Docker failure | L | SQLite + native + `DEMO_MODE=1` + backup video |

**Single-point-of-failure avoidance:** Core demo works with only FastAPI, OR-Tools, Canvas, regex, SQLite. All §26.4 enhancements are env-switchable.

---

## 16. Requirement Traceability

| # | Requirement (§26.3) | Implementation | P | §26.4 Tech | Feasibility |
|---|---|---|---|---|---|
| 1 | Warehouse environment | Grid + zones + Omniverse USD | P0 | Omniverse/Canvas | ✓ |
| 2 | Fleet registration | Vehicles CRUD + ROS namespace | P0 | PostgreSQL, ROS 2 | ✓ |
| 3 | NL interface | `/chat` + ChatPanel | P0 | React, FastAPI, Gemini | ✓ |
| 4 | Constraint extraction | Parse Agent (LLMTool + RegexFallback) | P0 | Gemini, NeMo | ✓ |
| 5 | Multi-agent orchestration | **NeMo AgentToolkit 6-agent workflow** | P0 | **NVIDIA NeMo Agent Toolkit** | ✓ |
| 6 | Task allocation | Allocate Agent (deterministic scorer) | P0 | — | ✓ |
| 7 | Route optimization | Optimize Agent (cuOpt primary, OR-Tools fallback) | P0 | cuOpt, OR-Tools | ✓ (dual) |
| 8 | Dynamic reopt | Monitor Agent + `/sim/block` + CV/ML events | P1 | NeMo, WS, MQTT | ✓ |
| 9 | Collision/congestion | Time-reservation A* in Simulate Agent | P1 | Omniverse/Canvas, A* | ✓ |
| 10 | Simulation | Simulate Agent (Omniverse 3D + Canvas 2D) | P0 | Omniverse, Canvas | ✓ (dual) |
| 11 | Sim-based validation | Simulate Agent dry-run mode | P1 | Omniverse/Canvas | ✓ |
| 12 | Dashboard | 7 React components | P0 | React, Tailwind, WS, MQTT | ✓ |
| 13 | Analytics | `/analytics` + baseline per batch | P1 | PostgreSQL, FastAPI | ✓ (measured) |

| §26.4 Technology | Used In | P |
|---|---|---|
| React.js + Tailwind CSS | Frontend (all panels) | P0 |
| Python + FastAPI | Backend (routers, agents, sim) | P0 |
| **NVIDIA NeMo Agent Toolkit** | 6-agent workflow | P0 |
| **Gemini (LLM)** | Parse Agent only | P0 |
| **cuOpt** | Optimize Agent (GPU) | P0 |
| **Google OR-Tools** | Optimize Agent (CPU) | P0 |
| **Omniverse Kit SDK** | Simulate Agent (3D) | P0 |
| **Canvas 2D** | Simulate Agent (fallback) | P0 |
| **ROS 2 Humble** | ROS bridge (pub/sub) | P1 |
| **OpenCV** | CV detector (RTSP → obstacles) | P1 |
| **PyTorch** | Demand forecast (LSTM) | P1 |
| **Scikit-learn** | Anomaly detection (IsolationForest) | P1 |
| **REST + WebSockets + MQTT** | All communication layers | P0 |
| **PostgreSQL** | Persistent state (all tables) | P0 |
| **Docker** | Compose (db, backend, frontend, mosquitto, rosbridge) | P0 |

---

## 17. Key References

- NVIDIA NeMo Agent Toolkit: https://github.com/NVIDIA/NeMo-Agent-Toolkit
- cuOpt: https://github.com/NVIDIA/cuOpt
- Google OR-Tools VRP: https://developers.google.com/optimization/routing/vrp
- Omniverse Kit SDK: https://docs.omniverse.nvidia.com/kit/docs/
- ROS 2 Humble: https://docs.ros.org/en/humble/
- OpenCV: https://opencv.org/
- PyTorch: https://pytorch.org/
- Scikit-learn: https://scikit-learn.org/
- FastAPI WebSockets: https://fastapi.tiangolo.com/advanced/websockets/
- MQTT (Mosquitto): https://mosquitto.org/
- Gemini API: https://ai.google.dev/

Verify pinned versions at install: `pip install nemo-agent-toolkit cuopt-python ortools torch scikit-learn opencv-python rclpy rosbridge-library paho-mqtt`

---

## 18. Implementation Checklist

- [ ] Repository initialized, Docker Compose up
- [ ] Database schema migrated, seed data loaded
- [ ] Parse Agent (Gemini + regex) returning valid TaskDraft
- [ ] Validate Agent checking zones/capacities
- [ ] Allocate Agent scoring deterministically
- [ ] Optimize Agent with OR-Tools (2s cap) + baseline
- [ ] NeMo workflow wired (6 agents, correct flow)
- [ ] Simulate Agent: Canvas renderer working
- [ ] A* with time-reservations passing tests
- [ ] WS + MQTT broadcasting positions @4 Hz
- [ ] `/sim/block` triggering live reopt
- [ ] OpenCV detector on simulated RTSP
- [ ] PyTorch LSTM forecast → proactive tasks
- [ ] Sklearn IsolationForest → anomaly events
- [ ] ROS 2 bridge pub/sub operational
- [ ] Frontend 7 panels consuming REST/WS/MQTT
- [ ] Analytics endpoint returning measured savings
- [ ] `DEMO_MODE=1` working offline
- [ ] All unit + integration tests passing
- [ ] Demo rehearsed ×2, backup video recorded

---

*Generated for MIRACLE hackathon project. Every requirement from §26.3 and §26.4 addressed with concrete, executable plan.*