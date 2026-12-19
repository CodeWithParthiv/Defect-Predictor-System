# Contributing

Thanks for helping. Bug reports, fixes, new language support and better models are all welcome.

## Set up

```bash
python3.11 -m venv .venv && . .venv/bin/activate     # Windows: py -3.11 -m venv .venv
pip install -r requirements.txt
cp .env.example .env                                  # set SECRET_KEY
python scripts/reset_db.py
python run.py
```

Use Python 3.11: the shipped models are pickled with the pinned scikit-learn version.

## Before you open a pull request

```bash
python -m pytest tests/unit tests/integration         # must pass
python -m pytest tests/selenium                       # if you touched templates, CSS or JS
python -m ruff check --select F,E9,B app scripts      # no new likely-bug findings
```

- Add or update tests for any behaviour you change.
- New interactive elements need a unique `id` and `data-testid`, documented in
  `docs/selenium-locators.md` (a test checks this).
- Keep the analysis pipeline (`app/services/pipeline.py` and below) free of Flask imports; the CLI
  and the Gradio demo use it too.
- Never execute submitted code. Parsing only.
- Model or data changes: report the evaluation the same way as `docs/results/RESULTS.md`
  (pooled CV and leave-one-project-out), and rerun `scripts/calibrate.py`.

## Good first contributions

- Static-analysis findings for JavaScript/TypeScript (e.g. ESLint) next to the Python ones.
- Process metrics from line churn (needs blobs for the history window).
- A model trained on modern Python defect data (BugsInPy, SZZ-labelled commits).

## Reporting security issues

Do not open a public issue; see [SECURITY.md](SECURITY.md).
