"""Public demo (Streamlit Community Cloud): paste a public GitHub/GitLab URL, get the ranked
defect-risk report. Same pipeline as the web app (app/services/pipeline.py), no accounts or
database, lower limits because anyone can use it.

Local run:  streamlit run demo/streamlit_app.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path

import pandas as pd
import sklearn
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from app.exceptions import SDPError  # noqa: E402
from app.ml.ml_model import ModelNotAvailableError  # noqa: E402
from app.services.code_repository import CodeRepository  # noqa: E402
from app.services.pipeline import run_pipeline  # noqa: E402
from app.services.prediction_engine import PredictionEngine  # noqa: E402
from app.services.report_service import ReportService  # noqa: E402

MAX_FILES = int(os.getenv("DEMO_MAX_FILES", "600"))
MAX_REPO_MB = int(os.getenv("DEMO_MAX_REPO_MB", "60"))
REPO_URL = "https://github.com/CodeWithParthiv/Defect-Predictor-System"
EXAMPLES = [("psf/requests", "https://github.com/psf/requests", "v2.31.0"),
            ("pallets/flask", "https://github.com/pallets/flask", "3.0.0")]

st.set_page_config(page_title="Defect Predictor", layout="wide")


@st.cache_resource
def _engine() -> PredictionEngine:
    return PredictionEngine.from_config(Config)


@st.cache_resource
def _repo() -> CodeRepository:
    root = Path(tempfile.gettempdir()) / "sdp-demo"
    root.mkdir(exist_ok=True)
    return CodeRepository(root, max_repo_bytes=MAX_REPO_MB * 1024 * 1024,
                          allowed_git_hosts=["github.com", "gitlab.com"], clone_timeout=90,
                          history_depth=300)


@st.cache_resource
def _gate() -> threading.Semaphore:
    """One analysis at a time on the shared free instance."""
    return threading.Semaphore(1)


@st.cache_data(ttl=3600, max_entries=20, show_spinner=False)
def analyse(url: str, ref: str) -> dict:
    repo, ws = _repo(), None
    if not _gate().acquire(timeout=1):
        raise SDPError("Another analysis is running on this free demo. Try again in a minute.")
    try:  # the gate is held from here; finally releases it exactly once
        ws = repo.from_git(url, ref or None)
        payload = run_pipeline(ws, _engine(), max_files=MAX_FILES, static_timeout=90)
        payload["source"] = {"url": url, "ref": ws.meta.get("ref"), "commit": ws.meta.get("commit")}
        return payload
    finally:
        if ws is not None:
            repo.cleanup(ws)
        _gate().release()


def files_frame(payload: dict) -> pd.DataFrame:
    df = _files_rows(payload)
    for col in ("hotspot", "commits"):  # None -> NaN for numeric sorting
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _files_rows(payload: dict) -> pd.DataFrame:
    return pd.DataFrame([{
        "file": f["path"], "risk": f["risk"], "score": f["probability"],
        # text, so files without a calibrated estimate show blank (Streamlit prints empty numbers as "None")
        "est. defect chance": f"{f['calibrated']:.0%}" if f.get("calibrated") is not None else "",
        "hotspot": f.get("hotspot"), "commits": (f.get("process") or {}).get("commits"),
        "findings": len(f.get("findings") or []),
        "riskiest unit": f"{f['driver']['unit']} (line {f['driver']['start_line']})" if f["driver"] else "",
        "top metrics": " · ".join(f"{m['label']} {m['value']:g} {'▲' if m['contribution'] > 0 else '▼'}"
                                  for m in f["top_metrics"][:3]),
    } for f in payload["files"]])


# ---------------------------------------------------------------------- page
st.title("Defect Predictor")
st.markdown(
    "Rank the files of a repository by **defect risk**. Every function and class is scored by a "
    "Random Forest trained on the NASA MDP and PROMISE defect datasets and explained with SHAP. "
    "Python files are also checked with **ruff** and **bandit**, and Git history adds **hotspots**: "
    "risky code that keeps changing. Code is parsed, never executed. "
    f"[Source code and the full web app]({REPO_URL})")

if "url" not in st.session_state:
    st.session_state.url, st.session_state.ref = EXAMPLES[0][1], EXAMPLES[0][2]

with st.form("analyse"):
    c1, c2, c3 = st.columns([5, 2, 1], vertical_alignment="bottom")
    url = c1.text_input("Public repository URL", key="url", placeholder="https://github.com/owner/repository")
    ref = c2.text_input("Branch, tag or commit", key="ref", placeholder="default branch")
    go = c3.form_submit_button("Analyze", type="primary", use_container_width=True)

st.caption("Examples: " + " · ".join(f"[{name}]({u}) at `{r or 'default branch'}`" for name, u, r in EXAMPLES)
           + f" · limits: public GitHub/GitLab repos, {MAX_FILES} source files, {MAX_REPO_MB} MB")

if go:
    try:
        with st.spinner("Cloning, measuring, scoring and checking the code. Large repositories take a minute or two."):
            st.session_state.payload = analyse(url.strip(), ref.strip())
    except (SDPError, ModelNotAvailableError) as exc:
        st.session_state.pop("payload", None)
        st.error(getattr(exc, "user_message", str(exc)))

payload = st.session_state.get("payload")
if payload:
    s, src = payload["summary"], payload["source"]
    f = s.get("findings") or {}
    st.subheader(src["url"].replace("https://", ""))
    st.caption(f"{src.get('ref') or 'default branch'} · commit {str(src.get('commit'))[:10]} · "
               f"analysed in {s['elapsed_sec']} s")
    k = st.columns(6)
    for col, (label, value) in zip(k, [("Files", s["files"]), ("High risk", s["risk_counts"]["High"]),
                                       ("Medium risk", s["risk_counts"]["Medium"]), ("Low risk", s["risk_counts"]["Low"]),
                                       ("Findings", f.get("total", 0)), ("Units scored", s["units"])]):
        col.metric(label, f"{value:,}")

    tab_files, tab_hot, tab_find, tab_dl = st.tabs(["Files ranked by risk", "Hotspots", "Findings", "Download"])
    with tab_files:
        st.dataframe(files_frame(payload), hide_index=True, use_container_width=True, column_config={
            "score": st.column_config.ProgressColumn("score", min_value=0, max_value=1, format="%.3f"),
            "hotspot": st.column_config.ProgressColumn("hotspot", min_value=0, max_value=1, format="%.2f"),
        })
        st.caption("Score ranks code within this project; bands: Medium ≥ 0.4, High ≥ 0.7. "
                   "The models learned from older C/Java projects: read the ranking as \"look here first\".")
    with tab_hot:
        h = payload.get("history")
        if h:
            st.caption(f"Risk × change frequency over the last {h['commits_analysed']:,} commits "
                       f"({h['oldest'][:10]} to {h['newest'][:10]}).")
            by_path = {x["path"]: x for x in payload["files"]}
            st.dataframe(pd.DataFrame([{
                "file": p, "hotspot": by_path[p]["hotspot"], "risk score": by_path[p]["probability"],
                "commits": by_path[p]["process"]["commits"], "authors": by_path[p]["process"]["authors"],
                "fix commits": by_path[p]["process"]["fix_commits"]} for p in s.get("hotspots", [])]),
                hide_index=True, use_container_width=True, column_config={
                    "hotspot": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})
        else:
            st.info("No Git history was available.")
    with tab_find:
        rows = [{"file": x["path"], "line": y["line"], "severity": y["severity"], "tool": y["tool"],
                 "code": y["code"], "message": y["message"]}
                for x in payload["files"] for y in (x.get("findings") or [])]
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        else:
            st.info("No ruff or bandit findings (only Python files are checked).")
    with tab_dl:
        st.download_button("Download files CSV", ReportService.to_csv(payload), "defect-risk-files.csv", "text/csv")
        st.download_button("Download full report (JSON)", json.dumps(payload, indent=1),
                           "defect-risk-report.json", "application/json")

st.caption(f"Python {sys.version.split()[0]} · scikit-learn {sklearn.__version__} · "
           "the shipped models expect Python 3.11 and scikit-learn 1.7.2")
