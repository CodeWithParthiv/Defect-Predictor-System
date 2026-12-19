"""Hugging Face Space (Gradio): paste a public GitHub URL, get the ranked defect-risk report.

Uses the same pipeline as the web app (app/services/pipeline.py), without accounts or a
database. Limits are lower than a self-hosted install because the demo is public.
Build the Space folder with `python scripts/build_space.py`.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import gradio as gr
import pandas as pd

from config import Config
from app.exceptions import SDPError
from app.ml.ml_model import ModelNotAvailableError
from app.services.code_repository import CodeRepository
from app.services.pipeline import run_pipeline
from app.services.prediction_engine import PredictionEngine
from app.services.report_service import ReportService

MAX_FILES = int(os.getenv("DEMO_MAX_FILES", "600"))
WORKSPACE = Path(tempfile.gettempdir()) / "sdp-space"
WORKSPACE.mkdir(exist_ok=True)

engine = PredictionEngine.from_config(Config)
repo = CodeRepository(WORKSPACE, max_repo_bytes=int(os.getenv("DEMO_MAX_REPO_MB", "60")) * 1024 * 1024,
                      allowed_git_hosts=["github.com", "gitlab.com"], clone_timeout=90,
                      history_depth=300)

CSS = """
.risk-High { color: #b91c1c; font-weight: 700; } .risk-Medium { color: #b45309; font-weight: 700; }
.risk-Low { color: #15803d; font-weight: 700; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; }
.kpi { border: 1px solid var(--border-color-primary); border-radius: 10px; padding: 10px 14px; }
.kpi b { display: block; font-size: 1.6rem; line-height: 1.2; } .kpi span { font-size: .75rem; opacity: .75; text-transform: uppercase; }
"""


def _summary_html(payload: dict, url: str, meta: dict) -> str:
    s = payload["summary"]
    rc = s["risk_counts"]
    f = s.get("findings") or {}
    kpis = [("Files", s["files"]), ("High risk", rc["High"]), ("Medium risk", rc["Medium"]),
            ("Low risk", rc["Low"]), ("Findings", f.get("total", 0)), ("Units scored", s["units"])]
    cells = "".join(f'<div class="kpi"><b>{v}</b><span>{k}</span></div>' for k, v in kpis)
    commit = meta.get("commit", "")[:10]
    return (f"<p><b>{url}</b> · {meta.get('ref', 'default branch')} · commit <code>{commit}</code> · "
            f"{s['elapsed_sec']} s</p><div class='kpis'>{cells}</div>")


def _files_table(payload: dict) -> pd.DataFrame:
    rows = []
    for f in payload["files"]:
        rows.append({
            "#": f["rank"], "file": f["path"], "risk": f["risk"], "score": f["probability"],
            "calibrated": f.get("calibrated"),
            "hotspot": f.get("hotspot"),
            "commits": (f.get("process") or {}).get("commits"),
            "findings": len(f.get("findings") or []),
            "driver": f"{f['driver']['unit']} (line {f['driver']['start_line']})" if f["driver"] else "",
            "top metrics": "; ".join(f"{m['label']}={m['value']:g} {'+' if m['contribution'] > 0 else '-'}"
                                     for m in f["top_metrics"][:3]),
        })
    return pd.DataFrame(rows)


def _findings_table(payload: dict) -> pd.DataFrame:
    rows = [{"file": f["path"], "line": x["line"], "severity": x["severity"], "tool": x["tool"],
             "code": x["code"], "message": x["message"]}
            for f in payload["files"] for x in (f.get("findings") or [])]
    return pd.DataFrame(rows, columns=["file", "line", "severity", "tool", "code", "message"])


def _hotspots_md(payload: dict) -> str:
    h = payload.get("history")
    if not h:
        return "_No Git history available._"
    by_path = {f["path"]: f for f in payload["files"]}
    lines = [f"Risk × change frequency over the last **{h['commits_analysed']}** commits "
             f"({h['oldest'][:10]} to {h['newest'][:10]}).", "",
             "| file | hotspot | risk score | commits | authors | fix commits |", "|---|---|---|---|---|---|"]
    for p in payload["summary"].get("hotspots", [])[:10]:
        f = by_path[p]
        pr = f["process"]
        lines.append(f"| `{p}` | {f['hotspot']:.2f} | {f['probability']:.2f} | {pr['commits']} | "
                     f"{pr['authors']} | {pr['fix_commits']} |")
    return "\n".join(lines)


def analyse(url: str, ref: str, progress=gr.Progress()):  # noqa: B008 (Gradio injects progress this way)
    url = (url or "").strip()
    if not url:
        raise gr.Error("Paste a public GitHub or GitLab repository URL.")
    ws = None
    try:
        progress(0.05, desc="Cloning the repository")
        ws = repo.from_git(url, ref or None)
        steps = iter([0.3, 0.6, 0.85])
        payload = run_pipeline(ws, engine, max_files=MAX_FILES, static_timeout=90,
                               progress=lambda stage: progress(next(steps, 0.9), desc=stage))
        meta = ws.meta
    except (SDPError, ModelNotAvailableError) as exc:
        raise gr.Error(getattr(exc, "user_message", str(exc))) from exc
    finally:
        if ws is not None:
            repo.cleanup(ws)

    out = Path(tempfile.mkdtemp(prefix="sdp-out-"))
    csv_path = out / "defect-risk-files.csv"
    csv_path.write_text(ReportService.to_csv(payload), encoding="utf-8")
    json_path = out / "defect-risk-report.json"
    json_path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    return (_summary_html(payload, url, meta), _files_table(payload), _hotspots_md(payload),
            _findings_table(payload), [str(csv_path), str(json_path)])


with gr.Blocks(title="Defect Predictor", css=CSS, theme=gr.themes.Soft(primary_hue="blue")) as demo:
    gr.Markdown(
        "# Defect Predictor\n"
        "Rank the files of a repository by **defect risk**. Each function and class is scored by a "
        "Random Forest trained on NASA MDP and PROMISE defect data, explained with SHAP, checked with "
        "**ruff** and **bandit**, and combined with Git history into **hotspots**. Code is parsed, never "
        "executed.\n\n"
        "Scores rank code *within* one project; the models learned from older C/Java projects, so treat "
        "them as \"look here first\", not as a verdict. "
        f"Demo limits: public repos, {MAX_FILES} source files, one analysis at a time.")
    with gr.Row():
        url = gr.Textbox(label="Repository URL", placeholder="https://github.com/owner/repository", scale=4)
        ref = gr.Textbox(label="Branch, tag or commit (optional)", placeholder="default branch", scale=2)
        go = gr.Button("Analyze", variant="primary", scale=1)
    gr.Examples([["https://github.com/psf/requests", "v2.31.0"], ["https://github.com/pallets/flask", ""]],
                inputs=[url, ref])
    summary = gr.HTML()
    with gr.Tab("Files ranked by risk"):
        files = gr.Dataframe(wrap=True, interactive=False)
    with gr.Tab("Hotspots"):
        hotspots = gr.Markdown()
    with gr.Tab("Findings (ruff, bandit)"):
        findings = gr.Dataframe(wrap=True, interactive=False)
    downloads = gr.Files(label="Download report")
    go.click(analyse, [url, ref], [summary, files, hotspots, findings, downloads])
    url.submit(analyse, [url, ref], [summary, files, hotspots, findings, downloads])

demo.queue(default_concurrency_limit=1, max_size=8)

if __name__ == "__main__":
    demo.launch()
