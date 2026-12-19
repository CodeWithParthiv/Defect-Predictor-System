"""The analysis pipeline without Flask: workspace -> metrics -> model scores -> process
metrics -> static findings. The web app (background jobs) and the Gradio demo both call
`run_pipeline`.
"""
from __future__ import annotations

import math
from typing import Callable

from app.metrics.metric_extractor import MetricExtractor
from app.metrics.static_analysis import analyse as static_analyse
from app.services.code_repository import Workspace
from app.services.prediction_engine import PredictionEngine

TOP_HOTSPOTS = 10


def run_pipeline(ws: Workspace, engine: PredictionEngine, *, max_files: int = 2000,
                 static_analysis: bool = True, static_timeout: float = 90,
                 progress: Callable[[str], None] = lambda _stage: None) -> dict:
    progress("Extracting code metrics")
    extraction = MetricExtractor(max_files).extract(ws.path)
    progress("Scoring with the model")
    payload = engine.predict(extraction)
    history = ws.meta.pop("history", None)  # bulky; lives in the payload, not submission meta
    add_process_metrics(payload, history)
    if static_analysis:
        progress("Running static analysis (ruff, bandit)")
        py = {f["path"] for f in payload["files"] if f["language"] == "python"}
        add_findings(payload, static_analyse(ws.path, py, static_timeout))
    return payload


def add_process_metrics(payload: dict, history: dict | None) -> None:
    """Attach per-file change history and a hotspot score (risk x change frequency).

    hotspot = probability * log(1 + commits) / log(1 + max commits). It is a heuristic
    ranking, not a trained model: code that looks risky *and* keeps changing first.
    """
    files = payload["files"]
    if not history:
        payload["history"] = None
        for f in files:
            f["process"] = f["hotspot"] = None
        return
    per_file = history["files"]
    max_commits = max((per_file.get(f["path"], {}).get("commits", 0) for f in files), default=0)
    for f in files:
        p = per_file.get(f["path"])
        f["process"] = p or {"commits": 0, "authors": 0, "fix_commits": 0, "last_changed": None}
        churn = math.log1p(f["process"]["commits"]) / math.log1p(max_commits) if max_commits else 0.0
        f["hotspot"] = round(f["probability"] * churn, 4)
    payload["history"] = {k: history[k] for k in ("commits_analysed", "oldest", "newest")}
    ranked = sorted((f for f in files if f["hotspot"]), key=lambda f: -f["hotspot"])
    payload["summary"]["hotspots"] = [f["path"] for f in ranked[:TOP_HOTSPOTS]]


def add_findings(payload: dict, result: dict) -> None:
    by_file = result["by_file"]
    total = high = 0
    for f in payload["files"]:
        f["findings"] = by_file.get(f["path"], [])
        total += len(f["findings"])
        high += sum(1 for x in f["findings"] if x["severity"] == "high")
    payload["summary"]["findings"] = {"total": total, "high": high,
                                      "files": sum(1 for f in payload["files"] if f["findings"]),
                                      "tools": result["tools"]}
