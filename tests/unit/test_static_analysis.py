import subprocess

from app.metrics import static_analysis
from app.metrics.static_analysis import analyse

BUGGY = '''import subprocess


def total(items=[]):
    items.append(1)
    return sum(items) + undefined_name


def run(cmd):
    return subprocess.call(cmd, shell=True)
'''


def test_findings_map_to_files(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "bad.py").write_text(BUGGY)
    (tmp_path / "pkg" / "clean.py").write_text("def f(x):\n    return x + 1\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "skip.py").write_text(BUGGY)

    result = analyse(tmp_path, {"pkg/bad.py", "pkg/clean.py"})

    assert result["tools"] == {"ruff": "ok", "bandit": "ok"}
    assert set(result["by_file"]) == {"pkg/bad.py"}
    codes = {(f["tool"], f["code"]) for f in result["by_file"]["pkg/bad.py"]}
    assert ("ruff", "F821") in codes      # undefined name
    assert ("ruff", "B006") in codes      # mutable default argument
    assert ("bandit", "B602") in codes    # shell=True
    first = result["by_file"]["pkg/bad.py"][0]
    assert first["severity"] == "high" and first["line"] >= 1


def test_no_python_files_skips_tools(tmp_path):
    assert analyse(tmp_path, set()) == {"tools": {}, "by_file": {}}


def test_tool_timeout_is_reported_not_raised(tmp_path, monkeypatch):
    def slow(*_a, **_k):
        raise subprocess.TimeoutExpired("x", 1)
    monkeypatch.setattr(static_analysis, "_run", slow)
    result = analyse(tmp_path, {"a.py"}, timeout=1)
    assert result["tools"] == {"ruff": "timed out after 1 s", "bandit": "timed out after 1 s"}
