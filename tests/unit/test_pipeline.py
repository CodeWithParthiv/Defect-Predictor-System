import shutil

from app.services.code_repository import Workspace
from app.services.pipeline import add_process_metrics, run_pipeline
from tests.conftest import SAMPLE_PROJECT


def _payload(*probs):
    return {"summary": {}, "files": [{"path": f"f{i}.py", "probability": p} for i, p in enumerate(probs)]}


def test_hotspot_combines_risk_and_change_frequency():
    payload = _payload(0.9, 0.9, 0.2)
    history = {"commits_analysed": 30, "oldest": "a", "newest": "b", "files": {
        "f0.py": {"commits": 20, "authors": 3, "fix_commits": 5, "last_changed": "b"},
        "f1.py": {"commits": 1, "authors": 1, "fix_commits": 0, "last_changed": "a"},
        "f2.py": {"commits": 20, "authors": 1, "fix_commits": 0, "last_changed": "b"}}}
    add_process_metrics(payload, history)
    f0, f1, f2 = payload["files"]
    assert f0["hotspot"] == 0.9            # riskiest and most changed
    assert f0["hotspot"] > f2["hotspot"] > 0 and f0["hotspot"] > f1["hotspot"]
    assert payload["summary"]["hotspots"][0] == "f0.py"
    assert payload["history"] == {"commits_analysed": 30, "oldest": "a", "newest": "b"}


def test_files_missing_from_history_get_zero_commits():
    payload = _payload(0.5)
    add_process_metrics(payload, {"commits_analysed": 1, "oldest": "a", "newest": "a", "files": {}})
    assert payload["files"][0]["process"]["commits"] == 0 and payload["files"][0]["hotspot"] == 0.0


def test_no_history_for_uploads():
    payload = _payload(0.5)
    add_process_metrics(payload, None)
    assert payload["history"] is None and payload["files"][0]["hotspot"] is None


def test_run_pipeline_end_to_end(engine, tmp_path):
    dest = tmp_path / "src"
    shutil.copytree(SAMPLE_PROJECT, dest)
    stages = []
    payload = run_pipeline(Workspace("x", dest, "zip", "sample.zip"), engine, progress=stages.append)
    assert stages == ["Extracting code metrics", "Scoring with the model",
                      "Running static analysis (ruff, bandit)"]
    assert payload["summary"]["findings"]["tools"] == {"ruff": "ok", "bandit": "ok"}
    assert all("findings" in f and f["hotspot"] is None for f in payload["files"])
