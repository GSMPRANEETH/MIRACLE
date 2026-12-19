from collections.abc import Mapping, Sequence
from functools import cache
import json
from pathlib import Path


MODEL_VERSION = "demo-lstm-v1"
LOOKBACK = 6
BUCKET_MINUTES = 15
COUNT_SCALE = 12


@cache
def _model():
    try:
        import torch
        from torch import nn
    except ImportError as error:
        raise RuntimeError("Install PyTorch to enable the warehouse demand forecast.") from error

    # Frozen weights trained on 768 synthetic count sequences with seeded trends and noise.
    weights = json.loads(Path(__file__).with_name("demand_weights.json").read_text(encoding="utf-8"))
    recurrent = nn.LSTMCell(input_size=1, hidden_size=4)
    output = nn.Linear(4, 1)
    with torch.no_grad():
        recurrent.weight_ih.copy_(torch.tensor(weights["input"]))
        recurrent.weight_hh.copy_(torch.tensor(weights["recurrent"]))
        recurrent.bias_ih.copy_(torch.tensor(weights["bias"]))
        recurrent.bias_hh.zero_()
        output.weight.copy_(torch.tensor([weights["output"]]))
        output.bias.copy_(torch.tensor(weights["intercept"]))
    return torch, recurrent.eval(), output.eval()


def forecast_demand(history_by_zone: Mapping[str, Sequence[int]]) -> list[dict]:
    """Forecast task counts in the next four 15-minute buckets by zone."""
    if not history_by_zone:
        return []
    torch, recurrent, output = _model()
    zones = sorted(history_by_zone)
    histories = []
    for zone in zones:
        history = list(history_by_zone[zone][-LOOKBACK:])
        history = [0] * (LOOKBACK - len(history)) + history
        histories.append([min(COUNT_SCALE, max(0, count)) / COUNT_SCALE for count in history])

    forecasts = []
    with torch.inference_mode():
        sequence = torch.tensor(histories, dtype=torch.float32).unsqueeze(-1)
        for horizon in (15, 30, 45, 60):
            hidden = torch.zeros((len(zones), 4))
            cell = torch.zeros_like(hidden)
            for step in sequence.unbind(dim=1):
                hidden, cell = recurrent(step, (hidden, cell))
            prediction = output(hidden).clamp(0, 1)
            for zone, count in zip(zones, prediction.squeeze(-1).tolist(), strict=True):
                forecasts.append({"zone_id": zone, "horizon_min": horizon,
                                  "predicted_task_count": round(count * COUNT_SCALE),
                                  "model_version": MODEL_VERSION})
            sequence = torch.cat((sequence[:, 1:], prediction.unsqueeze(1)), dim=1)
    return forecasts
