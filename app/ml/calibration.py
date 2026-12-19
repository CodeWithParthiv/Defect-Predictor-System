"""Probability calibration for the shipped models.

The raw Random Forest scores rank well but are not probabilities (SMOTE balances the
training classes, so raw scores sit far above the real defect rate). An isotonic map,
fitted on out-of-fold scores from project-grouped cross-validation, turns a raw score
into "the share of units with this score that were defective in the training data".

Isotonic regression is monotone, so ranking and the risk bands (which use the raw score)
do not change. The map is stored as plain JSON (models/calibration.json) and applied
with np.interp; it is only used while the model it was fitted for is active.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

FILENAME = "calibration.json"


def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Weighted mean |observed rate - mean prediction| over equal-width bins."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    ece = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            ece += m.mean() * abs(y[m].mean() - p[m].mean())
    return float(ece)


class Calibrator:
    def __init__(self, x: list[float], y: list[float], info: dict):
        self.x, self.y, self.info = np.asarray(x, float), np.asarray(y, float), info

    def __call__(self, p):
        return np.interp(p, self.x, self.y)

    @classmethod
    def load(cls, model_dir: Path, level: str, model_file: str | None) -> "Calibrator | None":
        path = Path(model_dir) / FILENAME
        if not path.exists() or not model_file:
            return None
        entry = json.loads(path.read_text(encoding="utf-8")).get(level)
        if not entry or entry.get("model_file") != model_file or not entry.get("applied"):
            return None  # fitted for another model version, or no better than raw scores
        return cls(entry["x"], entry["y"],
                   {k: v for k, v in entry.items() if k not in ("x", "y")})


def save(model_dir: Path, level: str, entry: dict) -> Path:
    path = Path(model_dir) / FILENAME
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data[level] = entry
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return path


if __name__ == "__main__":  # self-check
    cal = Calibrator([0.0, 0.5, 1.0], [0.0, 0.1, 0.6], {})
    assert np.allclose(cal([0.25, 0.75, 2.0]), [0.05, 0.35, 0.6])
    assert expected_calibration_error([0, 1], [0.0, 1.0]) == 0.0
    assert abs(expected_calibration_error([0, 0, 0, 1], [0.95] * 4) - 0.7) < 1e-9
    print("ok")
