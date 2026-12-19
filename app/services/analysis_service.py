"""Analysis jobs: validate the submission in the request, run the pipeline in a worker thread.

Request: validate input (and, for uploads, unpack them), create a queued Report, return.
Worker: clone (Git) -> pipeline.run_pipeline -> store payload. The report page polls
/reports/<id>/status until the job is done. Jobs live in this process; a restart marks
unfinished reports as failed (see `fail_interrupted`), so run one server process.
"""
from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import BinaryIO, Callable

from flask import Flask, current_app

from app.exceptions import SDPError
from app.extensions import db
from app.ml.ml_model import ModelNotAvailableError
from app.models import Report, ReportStatus, Submission, User
from app.models.user import utcnow
from app.services.audit_service import audit
from app.services.code_repository import CodeRepository, Workspace
from app.services.pipeline import run_pipeline
from app.services.prediction_engine import PredictionEngine

log = logging.getLogger(__name__)

_stages: dict[int, str] = {}  # report id -> current step, for the progress page
_executor_lock = threading.Lock()
_engine_lock = threading.Lock()


class ServerBusyError(SDPError):
    user_message = "The server is busy with other analyses. Please try again in a few minutes."


def get_engine() -> PredictionEngine:
    """One engine per app (models + SHAP explainers are cached inside it)."""
    ext = current_app.extensions
    with _engine_lock:
        if "prediction_engine" not in ext:
            ext["prediction_engine"] = PredictionEngine.from_config(current_app.config_obj)
    return ext["prediction_engine"]


def get_code_repository() -> CodeRepository:
    return CodeRepository.from_config(current_app.config_obj)


def stage(report_id: int) -> str | None:
    return _stages.get(report_id)


# ---------------------------------------------------------------------- submit
def analyse_upload(user: User, filename: str, stream: BinaryIO, title: str | None = None,
                   *, sync: bool | None = None) -> Report:
    _check_capacity()
    repo = get_code_repository()
    ws = repo.from_upload(filename, stream)  # raises SDPError on invalid input
    report = _create(user, ws.source_type, ws.source_name, ws.meta, title, _default_title(ws.source_name))
    _dispatch(report.id, repo, lambda: ws, sync)
    db.session.expire(report)  # a sync run updated it in another session
    return report


def analyse_git(user: User, url: str, title: str | None = None, *, ref: str | None = None,
                token: str | None = None, sync: bool | None = None) -> Report:
    cfg = current_app.config_obj
    _check_capacity()
    repo = get_code_repository()
    url = repo.validate_git_url(url)
    ref = repo.validate_git_ref(ref)
    if token and not cfg.ALLOW_GIT_TOKENS:
        raise SDPError("Access tokens for private repositories are turned off on this server.")
    report = _create(user, "git", url, {"ref": ref or "default branch"}, title, _default_title(url))
    _dispatch(report.id, repo, lambda: repo.from_git(url, ref, token), sync)
    db.session.expire(report)
    return report


def _check_capacity() -> None:
    active = db.session.scalar(db.select(db.func.count(Report.id))
                               .where(Report.status.in_(ReportStatus.ACTIVE)))
    if active >= current_app.config_obj.MAX_ACTIVE_ANALYSES:
        raise ServerBusyError()


def _create(user: User, source_type: str, source_name: str, meta: dict, title: str | None,
            default_title: str) -> Report:
    sub = Submission(user_id=user.id, source_type=source_type, source_name=source_name,
                     meta_json=json.dumps(meta))
    db.session.add(sub)
    db.session.flush()
    report = Report(submission_id=sub.id, user_id=user.id,
                    title=(title or "").strip()[:200] or default_title,
                    status=ReportStatus.QUEUED)
    db.session.add(report)
    db.session.commit()
    _stages[report.id] = "Waiting for a free worker"
    return report


def _dispatch(report_id: int, repo: CodeRepository, get_ws: Callable[[], Workspace],
              sync: bool | None) -> None:
    app = current_app._get_current_object()
    if sync if sync is not None else app.config_obj.ANALYSIS_SYNC:
        _run(app, report_id, repo, get_ws)
        return
    ext = app.extensions
    with _executor_lock:
        if "analysis_executor" not in ext:
            ext["analysis_executor"] = ThreadPoolExecutor(
                max_workers=max(1, app.config_obj.ANALYSIS_WORKERS), thread_name_prefix="analysis")
    ext["analysis_executor"].submit(_run, app, report_id, repo, get_ws)


# ---------------------------------------------------------------------- worker
def _run(app: Flask, report_id: int, repo: CodeRepository, get_ws: Callable[[], Workspace]) -> None:
    with app.app_context():
        cfg = app.config_obj
        report = db.session.get(Report, report_id)
        report.status = ReportStatus.RUNNING
        db.session.commit()
        ws = None

        def progress(text: str) -> None:
            _stages[report_id] = text

        try:
            if report.submission.source_type == "git":
                progress("Cloning the repository")
            ws = get_ws()
            payload = run_pipeline(ws, get_engine(), max_files=cfg.MAX_FILES_PER_ANALYSIS,
                                   static_analysis=cfg.STATIC_ANALYSIS,
                                   static_timeout=cfg.STATIC_ANALYSIS_TIMEOUT_SEC,
                                   progress=progress)
            progress("Saving the report")
            report.submission.meta_json = json.dumps(ws.meta)
            report.set_payload(payload)
            report.status = ReportStatus.DONE
            report.finished_at = utcnow()
            db.session.commit()
            s = payload["summary"]
            audit("analysis", f"report={report.id} source={ws.source_type}:{ws.source_name} "
                              f"files={s['files']} high={s['risk_counts']['High']}",
                  user_id=report.user_id)
        except SDPError as exc:
            _fail(report_id, exc.user_message)
        except ModelNotAvailableError as exc:  # admin must train/activate a model; say so
            _fail(report_id, f"Prediction model unavailable: {exc}")
        except Exception:
            log.exception("Analysis failed for report %s", report_id)
            _fail(report_id, "Unexpected error during analysis. The administrator can find "
                             "details in the logs.")
        finally:
            _stages.pop(report_id, None)
            if ws is not None:
                repo.cleanup(ws)
            db.session.remove()


def _fail(report_id: int, message: str) -> None:
    db.session.rollback()
    report = db.session.get(Report, report_id)
    report.status = ReportStatus.FAILED
    report.error = message
    report.finished_at = utcnow()
    db.session.commit()
    audit("analysis_failed", f"report={report.id} error={message}", user_id=report.user_id)


def fail_interrupted() -> int:
    """At startup: reports still queued/running belong to a previous process that died."""
    reports = db.session.scalars(db.select(Report).where(Report.status.in_(ReportStatus.ACTIVE))).all()
    for r in reports:
        r.status = ReportStatus.FAILED
        r.error = "The server restarted before this analysis finished. Please submit it again."
        r.finished_at = utcnow()
    db.session.commit()
    return len(reports)


def _default_title(source_name: str) -> str:
    name = source_name.rstrip("/").split("/")[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return name or "Analysis"
