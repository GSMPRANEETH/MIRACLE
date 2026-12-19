# MIRACLE

MIRACLE is a warehouse fleet demo for the first project review. It shows how an instruction becomes a forklift assignment, a route preview, and a delivery that can recover from a blocked lane.

## Start the first-review demo

Run this command with Python 3.12, uv, and Node.js 22.12 or newer installed.

```bash
bash run-review.sh
```

Open [the review demo](http://127.0.0.1:8000). The first run installs dependencies. Once the browser build and Python environment are ready, launch without downloading dependencies again.

```bash
uv run --no-sync uvicorn miracle.app:app --host 127.0.0.1 --port 8000
```

Set `GEMINI_API_KEY` in the server's environment before starting it to enable English input. `GEMINI_MODEL` defaults to `gemini-flash-latest`. The manual form and review example work without a key.

## Walkthrough

1. Enter “Move 450 kg from Receiving to Storage B within two minutes, high priority.” Use **Try example** to fill the manual form directly when demonstrating offline.
2. Preview the delivery. The optimizer assigns F-02, which can carry 900 kg. F-01 can carry 300 kg.
3. Start the delivery. Once F-02 picks up the load, close the northwest lane. Follow the route change through to delivery.
4. To show a held delivery, close both the northwest lane and east connector before F-02 reaches Storage B. Reopen the east connector to resume. Reset to restore the seeded scenario.

From Receiving to Storage B, the open route is 92 m and the route with the northwest lane closed is 102 m. A live detour starts from the forklift's next waypoint, so its remaining distance depends on when the lane is closed.

Run backend tests with `uv run --no-sync python -m unittest -v`. The browser uses the first-review map in [warehouse.gazebo.json](warehouse.gazebo.json). The full project scope is in [plan.md](plan.md), and the 3D walkthrough is available separately. [Gazebo setup](GAZEBO.md)
