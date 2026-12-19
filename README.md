# Defect Predictor

**Rank the files of a code base by how likely they are to contain defects, and see why.**

Paste a GitHub URL (any branch, tag or commit) or upload a project. Defect Predictor scores every
function and class with machine-learning models trained on public defect datasets, explains each
score with SHAP, adds line-level findings from static analysers, and combines the risk with Git
history to show the *hotspots*: risky code that also keeps changing.

**[Try the live demo](https://defect-predictor-system-by-parthiv.streamlit.app/)**: paste any public GitHub repository.

![Report page](docs/screenshots/report.png)

[![CI](https://github.com/CodeWithParthiv/Defect-Predictor-System/actions/workflows/ci.yml/badge.svg)](https://github.com/CodeWithParthiv/Defect-Predictor-System/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

| | |
|---|---|
| **Stack** | Python 3.11 · Flask · scikit-learn · imbalanced-learn · SHAP · SQLAlchemy/SQLite · radon · lizard · ruff · bandit · Git · Bootstrap 5 · Chart.js · Gradio · pytest · Selenium · Docker · GitHub Actions |
| **Input** | public (or, if enabled, private) GitHub / GitLab / Bitbucket repo at any ref, a ZIP, or a single file |
| **Output** | ranked files and units, SHAP explanations, ruff/bandit findings, hotspots, CSV / PDF / JSON |
| **Languages** | Python (all metrics); Java, C/C++, C#, JS/TS, Go, Kotlin, Swift, PHP, Scala, Rust (size and complexity metrics) |
| **Tests** | 182 unit and integration tests, 70 Selenium browser tests, CI on every push |

---

## What it does

1. **Fetches the code safely.** Shallow, blob-filtered fetch of the requested branch, tag or commit
   (with 300 commits of history), or a validated ZIP upload. Code is parsed, never executed.
2. **Measures it.** Per function: McCabe complexity, Halstead metrics, size. Per class: the CK
   object-oriented metrics (WMC, CBO, RFC, LCOM, ...).
3. **Scores it.** Two Random Forest models (function level, trained on NASA MDP; class level,
   trained on PROMISE) give each unit a risk score; a file is as risky as its riskiest unit.
4. **Explains it.** SHAP values show which metrics pushed each score up or down.
5. **Checks it.** ruff (rules that catch likely bugs: undefined names, mutable defaults, ...) and
   bandit (security) report concrete lines in Python files.
6. **Finds hotspots.** Change frequency, number of authors and bug-fix commits per file from Git
   history, combined with the risk score.

The analysis runs as a background job; the report page shows progress and updates itself.

| Analyze a repository | Line-level findings and per-unit scores |
|---|---|
| ![Upload](docs/screenshots/upload.png) | ![Findings](docs/screenshots/findings.png) |

| Dark mode | Login |
|---|---|
| ![Dark report](docs/screenshots/report-dark.png) | ![Login](docs/screenshots/login.png) |

---

## Engineering highlights

- **Honest evaluation.** Models are compared with repeated stratified CV *and* leave-one-project-out
  CV, because pooled CV overstates how well a model transfers to a new project
  (function level: 0.734 pooled vs 0.695 cross-project ROC-AUC).
- **Calibration only where it holds.** Raw Random Forest scores are not probabilities. An isotonic
  map fitted on out-of-fold scores from project-grouped CV is applied *only* when it beats the raw
  scores on held-out projects. It does at class level (ECE 0.085 → 0.026); it does not at function
  level (0.086 → 0.122, because defect rates differ widely between NASA projects), so function
  scores stay uncalibrated and the UI says so. See `scripts/calibrate.py`.
- **Background jobs without new infrastructure.** A thread pool in the web process, a capacity
  limit, a polled status endpoint, and clean failure of jobs interrupted by a restart.
- **Untrusted input handling.** Zip-slip, symlink, zip-bomb and encrypted-archive checks; HTTPS-only
  Git with a host allow-list; ref names validated against option and refspec injection; access
  tokens passed to git through `GIT_CONFIG_*` environment variables, never on a command line, in a
  URL, a log or the database.
- **One pipeline, three front ends.** `app/services/pipeline.py` has no Flask dependency; the web
  app, the CLI (`scripts/predict.py`) and the Gradio demo all call it.
- **Testable UI.** Every interactive element has a stable `data-testid`; a test fails if one is
  missing from `docs/selenium-locators.md`.

```mermaid
flowchart LR
    U[Web UI / CLI / Gradio] --> S[analysis_service<br/>background jobs]
    S --> R[CodeRepository<br/>clone or unpack, history]
    R --> P[pipeline.run_pipeline]
    P --> M[MetricExtractor<br/>radon · lizard · CK]
    P --> E[PredictionEngine<br/>RF models · SHAP · calibration]
    P --> A[static_analysis<br/>ruff · bandit]
    P --> H[process metrics<br/>hotspots]
    S --> D[(SQLite<br/>reports)]
```

---

## Model results

Cleaned, pooled datasets; repeated stratified 5-fold × 5 CV (mean ± std) and leave-one-project-out
(LOPO). Full tables, significance tests and plots: [docs/results/RESULTS.md](docs/results/RESULTS.md).

| Level | Rows | Model | ROC-AUC (CV) | Recall @0.5 | ROC-AUC (LOPO) | Calibrated |
|---|---|---|---|---|---|---|
| Function (NASA MDP, 11 projects) | 15,184 | RF + SMOTE | **0.734 ± 0.009** | 0.376 | 0.695 | no (did not help on unseen projects) |
| Class (PROMISE CK, 37 releases) | 8,466 | RF + SMOTE | **0.741 ± 0.009** | 0.550 | 0.678 | yes (ECE 0.085 → 0.026) |

An ROC-AUC around 0.7 is typical for cross-project defect prediction. Use the ranking to decide
where to look first, not as a verdict on a file.

---

## Quick start

### Docker

```bash
git clone https://github.com/CodeWithParthiv/Defect-Predictor-System.git && cd Defect-Predictor-System
docker build -t defect-predictor .
docker run -p 5000:5000 -e SECRET_KEY=change-me -e SEED_DEMO_DATA=1 -e SHOW_DEMO_ACCOUNTS=1 defect-predictor
# open http://127.0.0.1:5000 and log in as dev@test.com / Test@1234
```

### Local (Python 3.11 exactly: the shipped models are pickled with the pinned scikit-learn)

```bash
python3.11 -m venv .venv && . .venv/bin/activate      # Windows: py -3.11 -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then set SECRET_KEY
python scripts/reset_db.py                             # tables, demo users, sample report
python run.py                                          # http://127.0.0.1:5000
```

Demo accounts (created by `reset_db.py` / `seed.py`; change or remove them on any shared server):

| Email | Password | Role |
|---|---|---|
| `dev@test.com` | `Test@1234` | Developer: analyze code, see own reports |
| `qa@test.com` | `Test@1234` | QA Engineer: see all reports, compare runs |
| `admin@test.com` | `Test@1234` | Admin: users, models, retraining, logs |

### Command line

```bash
python scripts/predict.py --git https://github.com/psf/requests --ref v2.31.0 --json out.json
python scripts/predict.py path/to/project --pdf report.pdf --csv report.csv
```

---

## Public demo (Streamlit Community Cloud)

Live: **https://defect-predictor-system-by-parthiv.streamlit.app/**

`demo/streamlit_app.py` is a small front end on the same pipeline: paste a public GitHub or
GitLab URL (and optionally a branch, tag or commit) and get the ranked files, hotspots, findings
and CSV/JSON downloads. No accounts or database; lower limits (600 source files, 60 MB, one
analysis at a time, results cached for an hour).

```bash
pip install -r demo/requirements.txt
streamlit run demo/streamlit_app.py
```

To deploy for free: sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub,
choose **Create app** → this repository, branch `main`, main file `demo/streamlit_app.py`, and in
**Advanced settings** pick Python 3.11.

A Gradio version for Hugging Face Spaces is in `space/` (`python scripts/build_space.py`), but
Hugging Face now requires a PRO subscription for Python Spaces.

---

## Using the web app

| Page | URL | Who | What |
|---|---|---|---|
| Dashboard | `/dashboard` | all roles | totals by risk, recent reports, active models |
| Analyze code | `/upload` | Developer, Admin | file, `.zip` (≤ 20 MB) or Git URL with optional branch/tag/commit |
| Reports | `/reports` | all (Developers see their own) | sortable list, filter by risk |
| Report | `/reports/<id>` | owner, QA, Admin | progress while running; KPIs, charts, hotspots, ranked files with filters, unit drill-down with findings, CSV / units CSV / PDF |
| Compare runs | `/reports/compare` | QA, Admin | per-file score changes between two reports |
| Users / Models / Logs | `/admin/*` | Admin | roles; activate or retrain models; audit trail |
| Health | `/health` | public | JSON status |

**Reading a report.** *Score* is the model output used for ranking and the risk bands
(Low < 0.4 ≤ Medium < 0.7 ≤ High, configurable). *≈ % est.* is the calibrated probability, shown
only where calibration held up. ▲ / ▼ chips are SHAP contributions. *Hotspot* =
score × log(1 + commits) / log(1 + max commits).

---

## Configuration

Copy `.env.example` to `.env`. Everything has a safe default except `SECRET_KEY`.

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | placeholder | **set a random value** (sessions, CSRF) |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | bind address for `run.py` |
| `DATABASE_URL` | `sqlite:///instance/sdp.db` | SQLAlchemy URL |
| `MAX_UPLOAD_MB` / `MAX_REPO_MB` / `MAX_FILES_PER_ANALYSIS` | `20` / `100` / `2000` | input limits |
| `GIT_CLONE_TIMEOUT_SEC` | `60` | total time for fetching a repository |
| `GIT_HISTORY_DEPTH` | `300` | commits of history for hotspots |
| `ALLOWED_GIT_HOSTS` | `github.com,gitlab.com,bitbucket.org` | Git host allow-list |
| `ALLOW_GIT_TOKENS` | `0` | accept access tokens for private repos (users hand them to your server) |
| `ANALYSIS_WORKERS` / `MAX_ACTIVE_ANALYSES` | `2` / `10` | background job threads / queued + running limit |
| `STATIC_ANALYSIS` / `STATIC_ANALYSIS_TIMEOUT_SEC` | `1` / `90` | ruff + bandit on Python files |
| `RISK_MEDIUM_THRESHOLD` / `RISK_HIGH_THRESHOLD` | `0.4` / `0.7` | risk bands |
| `EXACT_SHAP_BUDGET_SEC` | `15` | seconds of exact SHAP per analysis |
| `SHOW_DEMO_ACCOUNTS` | `0` | show demo logins on the login page |

Run one server process (jobs live in it): `gunicorn run:app --workers 1 --threads 8`.

---

## Testing

```bash
python -m pytest tests/unit tests/integration     # 182 tests, about 1 minute
python -m pytest tests/selenium                    # 70 browser tests, headless Chrome
python -m pytest -m "not network"                  # skip tests that clone from GitHub
```

| Suite | Covers |
|---|---|
| `tests/unit` | metrics and Halstead formulas, preprocessing, all model families, registry, calibration, prediction invariants, SHAP, ingestion security (zip-slip, bombs, symlinks, URL and ref validation, token handling), git fetch with a scripted fake, process metrics, static analysis, pipeline |
| `tests/integration` | auth and role matrix, uploads, background jobs and capacity limit, report visibility, exports, compare, admin, CLI, error pages, CSRF; test-id audit of every page; locator-doc sync |
| `tests/selenium` | Page Object Model tests: login, upload to report, drill-down, exports, role access, browser skills |

Locators: [docs/selenium-locators.md](docs/selenium-locators.md). Selenium guide:
[docs/Selenium_Testing_Guide.pdf](docs/Selenium_Testing_Guide.pdf).

---

## Retraining and calibration

```bash
python scripts/train.py                 # both levels, 5x5 CV, save + activate the best (~17 min)
python scripts/calibrate.py             # refit calibration for the active models
```

`models/registry.json` lists every model version and the active one; `models/calibration.json`
holds the isotonic maps with their held-out Brier score and ECE. Admins can also retrain from the
web UI with the built-in data or an uploaded CSV.

---

## Project structure

```
app/
  services/   code_repository (fetch/unpack), pipeline, analysis_service (jobs),
              prediction_engine, report_service, training_service, ...
  metrics/    metric_extractor, python_metrics, oo_metrics, halstead, lizard_metrics,
              process_metrics, static_analysis
  ml/         features, data_preprocessor, ml_model, registry, trainer, explain, calibration
  routes/ models/ templates/ static/
space/        Gradio demo (Hugging Face Space)
scripts/      predict, train, calibrate, build_space, seed, reset_db, download_datasets, ...
models/       shipped v1 models, registry.json, calibration.json
data/         NASA MDP + PROMISE (raw, with checksums), sample project
docs/         results/, screenshots/, selenium-locators.md, PLAN.md (original design record)
tests/        unit/, integration/, selenium/
```

---

## Security

Submitted code is parsed and never executed. See [SECURITY.md](SECURITY.md) for the input
handling details and how to report a vulnerability. The demo accounts have published passwords;
remove them on any shared deployment.

---

## Limitations

- **Domain shift.** The models learned from NASA (C/Java functions) and PROMISE (Java classes)
  projects and are applied to any code, Python included. Treat scores as a ranking within one
  project.
- Non-Python files get size and complexity metrics only (no OO metrics, approximate Halstead), and
  no static-analysis findings.
- Hotspots cover the fetched history window (`GIT_HISTORY_DEPTH` commits), and "fix commits" are
  detected from commit messages.
- Jobs run inside the web process: a restart fails running analyses (they can be resubmitted).
- A retrain on modern Python/JavaScript defect data (e.g. BugsInPy, SZZ-labelled GitHub history) is
  the obvious next step.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Issues and pull requests are welcome.

## Data sources and citations

- M. Shepperd, Q. Song, Z. Sun, C. Mair. *Data Quality: Some Comments on the NASA Software Defect Datasets.* IEEE TSE 39(9), 2013.
- M. Jureczko, L. Madeyski. *Towards identifying software project clusters with regard to defect prediction.* PROMISE 2010.
- S. Chidamber, C. Kemerer. *A Metrics Suite for Object Oriented Design.* IEEE TSE 20(6), 1994.
- T. McCabe. *A Complexity Measure.* IEEE TSE 2(4), 1976. M. Halstead. *Elements of Software Science.* 1977.
- S. Lundberg, S.-I. Lee. *A Unified Approach to Interpreting Model Predictions.* NeurIPS 2017.
- A. Tornhill. *Your Code as a Crime Scene.* Pragmatic Bookshelf, 2015 (hotspots).

Dataset checksums: `data/raw/manifest.json`; details: `data/raw/SOURCES.md`.

## License

[MIT](LICENSE).
