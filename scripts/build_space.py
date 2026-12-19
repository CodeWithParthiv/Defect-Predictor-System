"""Assemble the Hugging Face Space folder (Gradio demo) in dist/space.

python scripts/build_space.py
cd dist/space && git init && git lfs install && git lfs track "*.joblib" \
  && git add . && git commit -m "Deploy" \
  && git remote add origin https://huggingface.co/spaces/<user>/<space> && git push -u origin main

The Space gets the analysis code (app/ without the web UI), config.py, the shipped models and
space/space_app.py as its entry point. Model files are >10 MB, so the Space repo needs Git LFS.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "dist" / "space"
GRADIO_VERSION = "5.9.1"
DEV_ONLY = ("pytest", "pytest-cov", "selenium")

README = f"""---
title: Defect Predictor
emoji: 🐞
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: {GRADIO_VERSION}
python_version: "3.11"
app_file: space_app.py
pinned: false
license: mit
short_description: Rank a repository's files by defect risk
---

# Defect Predictor (demo)

Paste a public GitHub or GitLab URL to rank its files by defect risk, with SHAP explanations,
ruff/bandit findings and Git hotspots. This Space runs the analysis pipeline of the open-source
Defect Predictor web app; the full app (accounts, saved reports, PDF export, retraining) is
self-hosted.

Source code: https://github.com/CodeWithParthiv/Defect-Predictor-System
"""


def main() -> int:
    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "templates", "static")
    shutil.copytree(ROOT / "app", DEST / "app", ignore=ignore)
    (DEST / "models").mkdir()
    for f in (ROOT / "models").iterdir():
        if f.suffix in (".joblib", ".json"):
            shutil.copy2(f, DEST / "models" / f.name)
    shutil.copy2(ROOT / "config.py", DEST / "config.py")
    shutil.copy2(ROOT / "space" / "space_app.py", DEST / "space_app.py")
    shutil.copy2(ROOT / "LICENSE", DEST / "LICENSE")

    reqs = [line for line in (ROOT / "requirements.txt").read_text().splitlines()
            if line.strip() and not line.startswith("#") and line.split("==")[0] not in DEV_ONLY]
    # gradio 5.9 needs huggingface_hub 0.x (1.x dropped APIs and the requests dependency it uses)
    pins = [f"gradio=={GRADIO_VERSION}", "huggingface_hub==0.27.0"]
    (DEST / "requirements.txt").write_text("\n".join(reqs + pins) + "\n")
    (DEST / "README.md").write_text(README, encoding="utf-8")
    (DEST / ".gitattributes").write_text("*.joblib filter=lfs diff=lfs merge=lfs -text\n")
    size = sum(p.stat().st_size for p in DEST.rglob("*") if p.is_file())
    print(f"Space folder ready: {DEST} ({size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
