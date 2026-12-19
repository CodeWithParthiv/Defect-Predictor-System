"""Concrete findings for Python files from two static analysers.

* ruff, restricted to rules that point at likely bugs (pyflakes errors, syntax errors,
  flake8-bugbear, pylint errors), not style.
* bandit, for security issues (medium confidence or higher).

Both only parse the code; nothing submitted is imported or executed. The ML model gives a
risk *ranking*; these give line-level evidence a developer can act on.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path

from app.metrics.languages import IGNORED_DIRS

log = logging.getLogger(__name__)

RUFF_SELECT = "F,E9,B,PLE"
# Noise for this purpose: unused/star imports and FastAPI-style calls in defaults.
RUFF_IGNORE = "F401,F403,F405,B008"
BANDIT_SKIP = "B101"  # assert statements, which every test suite uses
MAX_FINDINGS_PER_FILE = 50


def _run(args: list[str], cwd: Path, timeout: float) -> str:
    proc = subprocess.run([sys.executable, "-m", *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return proc.stdout


def _rel(root: Path, filename: str) -> str:
    p = Path(filename)
    if not p.is_absolute():
        p = root / p
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def ruff_findings(root: Path, timeout: float) -> list[dict]:
    out = _run(["ruff", "check", "--isolated", "--no-cache", "--exit-zero",
                "--output-format", "json", "--select", RUFF_SELECT, "--ignore", RUFF_IGNORE,
                "--exclude", ",".join(sorted(IGNORED_DIRS)), "."], root, timeout)
    return [{"tool": "ruff", "code": f["code"] or "E999", "message": f["message"],
             "line": f["location"]["row"],
             # undefined names, syntax errors and pylint errors break at runtime
             "severity": "high" if (f["code"] or "E9").startswith(("F82", "E9", "PLE")) else "medium",
             "path": _rel(root, f["filename"]),
             "url": f.get("url")} for f in json.loads(out or "[]")]


def bandit_findings(root: Path, timeout: float) -> list[dict]:
    out = _run(["bandit", "-r", ".", "-f", "json", "-q", "-ii", "-s", BANDIT_SKIP,
                "-x", ",".join(f"./{d}" for d in sorted(IGNORED_DIRS))], root, timeout)
    results = json.loads(out or "{}").get("results", [])
    return [{"tool": "bandit", "code": r["test_id"], "message": r["issue_text"],
             "line": r["line_number"], "severity": r["issue_severity"].lower(),
             "path": _rel(root, r["filename"]),
             "url": r.get("more_info")} for r in results]


def analyse(root: Path, python_files: set[str], timeout: float = 90) -> dict:
    """Findings per analysed Python file, plus which tools ran. Never raises: a tool that
    fails or times out is reported in `tools` and the analysis carries on."""
    result: dict = {"tools": {}, "by_file": {}}
    if not python_files:
        return result
    for name, fn in (("ruff", ruff_findings), ("bandit", bandit_findings)):
        try:
            findings = fn(Path(root), timeout)
            result["tools"][name] = "ok"
        except subprocess.TimeoutExpired:
            result["tools"][name] = f"timed out after {timeout:.0f} s"
            continue
        except Exception as exc:  # missing tool, bad JSON
            log.warning("%s failed: %s", name, exc)
            result["tools"][name] = "failed"
            continue
        for f in findings:
            if f["path"] in python_files:
                result["by_file"].setdefault(f.pop("path"), []).append(f)
    for path, items in result["by_file"].items():
        items.sort(key=lambda f: ({"high": 0, "medium": 1, "low": 2}.get(f["severity"], 3), f["line"]))
        del items[MAX_FINDINGS_PER_FILE:]
    return result
