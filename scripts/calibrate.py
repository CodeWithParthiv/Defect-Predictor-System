"""Fit the isotonic calibration map for the active model of each level.

python scripts/calibrate.py                 # both levels
python scripts/calibrate.py --level function

Out-of-fold raw scores come from 5-fold StratifiedGroupKFold grouped by project, so each
score is for a project the model did not see (closer to scoring someone else's repo).
The reported "calibrated" Brier score and ECE are cross-fitted: the isotonic map for
each fold is fitted on the other folds' scores, so they are not in-sample numbers.
A map is marked "applied" only if it lowers both ECE and Brier score on held-out projects.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.base import clone
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from app.ml import calibration  # noqa: E402
from app.ml.data_preprocessor import DataPreprocessor  # noqa: E402
from app.ml.features import LEVELS  # noqa: E402
from app.ml.registry import ModelRegistry  # noqa: E402

FOLDS = 5
SEED = 42


def _iso() -> IsotonicRegression:
    return IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")


def calibrate(level: str, registry: ModelRegistry) -> dict:
    model = registry.load_active(level)
    X, y, groups = DataPreprocessor(level).prepare_training(Config.RAW_DATA_DIR)
    X, y = X[model.features], y.to_numpy()
    folds = list(StratifiedGroupKFold(FOLDS, shuffle=True, random_state=SEED).split(X, y, groups))

    raw = np.zeros(len(y))
    for k, (tr, te) in enumerate(folds, 1):
        pipe = clone(model.pipeline).fit(X.iloc[tr], y[tr])
        raw[te] = pipe.predict_proba(X.iloc[te])[:, 1]
        print(f"  [{level}] fold {k}/{FOLDS}: {len(te)} rows scored", flush=True)

    cross_fitted = np.zeros(len(y))
    for tr, te in folds:
        cross_fitted[te] = _iso().fit(raw[tr], y[tr]).predict(raw[te])
    final = _iso().fit(raw, y)

    entry = {
        "model_file": model.metadata["file"],
        "method": f"isotonic on out-of-fold scores, {FOLDS}-fold StratifiedGroupKFold by project",
        "fitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": int(len(y)),
        "base_rate": round(float(y.mean()), 4),
        "auc_oof": round(float(roc_auc_score(y, raw)), 4),
        "brier_raw": round(float(brier_score_loss(y, raw)), 4),
        "brier_calibrated": round(float(brier_score_loss(y, cross_fitted)), 4),
        "ece_raw": round(calibration.expected_calibration_error(y, raw), 4),
        "ece_calibrated": round(calibration.expected_calibration_error(y, cross_fitted), 4),
        # Only ship a map that beats the raw scores on held-out projects.
        "applied": None,
        "x": [round(float(v), 6) for v in final.X_thresholds_],
        "y": [round(float(v), 6) for v in final.y_thresholds_],
    }
    entry["applied"] = (entry["ece_calibrated"] < entry["ece_raw"]
                        and entry["brier_calibrated"] <= entry["brier_raw"])
    calibration.save(registry.model_dir, level, entry)
    return entry


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--level", choices=LEVELS)
    args = ap.parse_args()
    registry = ModelRegistry(Config.MODEL_DIR)
    for level in [args.level] if args.level else LEVELS:
        e = calibrate(level, registry)
        print(f"{level}: base rate {e['base_rate']:.3f}, OOF AUC {e['auc_oof']:.3f} | "
              f"Brier {e['brier_raw']:.4f} -> {e['brier_calibrated']:.4f} | "
              f"ECE {e['ece_raw']:.4f} -> {e['ece_calibrated']:.4f} | "
              f"{'applied' if e['applied'] else 'NOT applied (no gain on held-out projects)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
