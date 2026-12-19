from functools import cache
from math import isfinite
from random import Random


@cache
def _model():
    try:
        from sklearn.ensemble import IsolationForest
    except ImportError as error:
        raise RuntimeError("Install scikit-learn to enable warehouse anomaly detection.") from error

    rng = Random(2026)
    moving = [(rng.uniform(0.6, 2), rng.uniform(0, 0.35), 0.0) for _ in range(180)]
    parked = [(0.0, rng.uniform(0, 0.18), rng.uniform(0, 30)) for _ in range(100)]
    return IsolationForest(n_estimators=64, contamination=0.03, random_state=2026).fit(moving + parked)


def detect_anomaly(
    *, vehicle_id: str, speed_mps: float, deviation_m: float, idle_seconds: float,
) -> dict:
    """Score a simulated forklift observation against a fixed demo baseline."""
    observation = [speed_mps, deviation_m, idle_seconds]
    if any(not isfinite(value) or value < 0 for value in observation):
        raise ValueError("Anomaly inputs must be finite, nonnegative measurements.")
    score = float(_model().decision_function([observation])[0])
    anomalous = score < 0
    reason = "Telemetry is outside the simulated operating baseline." if anomalous else "Telemetry is within the simulated baseline."
    return {"vehicle_id": vehicle_id, "score": score, "is_anomaly": anomalous, "reason": reason}
