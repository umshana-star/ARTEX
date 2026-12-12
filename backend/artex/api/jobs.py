"""Phase 5 API: jobs, worker registry and live progress.

Polling is the progress channel: `GET /api/jobs/{id}` returns the state, the
progress, the step trace and the timings. It is cheap (one indexed row plus its
steps) and it never invents a step.
"""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.deps import current_account, require_operator
from ..db import get_session
from ..models import Assessment, Job, JobStep, OperatorAccount, RetestAttempt, Worker
from ..runtime import jobs as runtime
from ..settings_store import concurrency

router = APIRouter(prefix="/api", tags=["phase5"])

ID_PATTERN = set("0123456789abcdef")
OFFLINE_AFTER_SECONDS = 120


def _valid_id(value: str) -> bool:
    return len(value) == 32 and all(c in ID_PATTERN for c in value)


def _iso(value: dt.datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.isoformat()


def _duration_ms(job: Job) -> int | None:
    if job.started_at is None:
        return None
    end = job.finished_at or dt.datetime.now(dt.timezone.utc)
    start = job.started_at
    if start.tzinfo is None:
        start = start.replace(tzinfo=dt.timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=dt.timezone.utc)
    return max(0, int((end - start).total_seconds() * 1000))


def step_dict(step: JobStep) -> dict:
    return {
        "id": step.id, "index": step.index_no, "role": step.role,
        "name": step.name, "state": step.state, "detail": step.detail or {},
        "prompt_tokens": step.prompt_tokens,
        "completion_tokens": step.completion_tokens,
        "cost_usd": round(float(step.cost_usd or 0.0), 6),
        "started_at": _iso(step.started_at), "finished_at": _iso(step.finished_at),
        "duration_ms": (
            int((step.finished_at - step.started_at).total_seconds() * 1000)
            if step.finished_at and step.started_at else None),
    }


def job_dict(session: Session, job: Job, *, with_steps: bool = False) -> dict:
    a = session.get(Assessment, job.assessment_id) if job.assessment_id else None
    out = {
        "id": job.id, "type": job.type, "target": job.target or None,
        "assessment_id": job.assessment_id,
        "assessment_name": a.name if a else None,
        "state": job.state, "progress": job.progress,
        "progress_detail": job.progress_detail or None,
        "operator": job.started_by, "error": job.error or None,
        "cancel_requested": bool(job.cancel_requested),
        "result": job.result or {},
        "created_at": _iso(job.created_at),
        "started_at": _iso(job.started_at),
        "finished_at": _iso(job.finished_at),
        "duration_ms": _duration_ms(job),
    }
    if with_steps:
        out["steps"] = [step_dict(s) for s in job.steps]
    return out


def worker_dict(worker: Worker, now: dt.datetime) -> dict:
    heartbeat = worker.last_heartbeat
    if heartbeat is not None and heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=dt.timezone.utc)
    online = (heartbeat is not None and
              (now - heartbeat).total_seconds() <= OFFLINE_AFTER_SECONDS)
    return {
        "id": worker.id, "name": worker.name, "role": worker.role,
        "state": worker.state if online else "offline",
        "online": online,
        "current_job_id": worker.current_job_id,
        "last_heartbeat": _iso(heartbeat),
        "jobs_done": worker.jobs_done, "jobs_failed": worker.jobs_failed,
        "note": worker.note or None,
    }


# ------------------------------------------------------------------- jobs ---

class JobCreateIn(BaseModel):
    model_config = {"extra": "forbid"}
    type: Literal["discovery", "retest"]
    assessment_id: str
    target: str = Field(default="", max_length=300)
    retest_id: str | None = Field(default=None, max_length=32)


@router.get("/jobs")
def list_jobs(state: str | None = Query(default=None),
              type: str | None = Query(default=None),
              page: int = Query(default=1, ge=1),
              page_size: int = Query(default=25, ge=1, le=100),
              session: Session = Depends(get_session),
              _acct: OperatorAccount = Depends(current_account)) -> dict:
    stmt = select(Job).order_by(Job.created_at.desc())
    if state:
        stmt = stmt.where(Job.state == state)
    if type:
        stmt = stmt.where(Job.type == type)
    rows = session.execute(stmt).scalars().all()
    total = len(rows)
    window = rows[(page - 1) * page_size: page * page_size]
    return {"items": [job_dict(session, j) for j in window], "total": total,
            "page": page, "page_size": page_size}


@router.post("/jobs", status_code=201)
def create_job(payload: JobCreateIn, session: Session = Depends(get_session),
               operator: OperatorAccount = Depends(require_operator)) -> dict:
    a = session.get(Assessment, payload.assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")
    params: dict = {}
    target = payload.target
    if payload.type == "retest":
        if not payload.retest_id or not _valid_id(payload.retest_id):
            raise HTTPException(422, "retest_id is required for a retest job")
        attempt = session.get(RetestAttempt, payload.retest_id)
        if attempt is None:
            raise HTTPException(404, "retest attempt not found")
        if attempt.result != "pending":
            raise HTTPException(409, "this retest already has a result")
        params = {"retest_id": attempt.id}
        if not target:
            target = a.targets[0].value if a.targets else ""
    else:
        if a.authorization is None:
            raise HTTPException(409, "the assessment is not authorized")
        if not a.targets:
            raise HTTPException(409, "the assessment has no targets")
        if not target:
            target = a.targets[0].value
    job = runtime.create_job(
        session, job_type=payload.type, assessment_id=a.id, target=target,
        params=params, actor=f"operator:{operator.username}")
    runtime.dispatch()
    return job_dict(session, job)


@router.get("/jobs/{job_id}")
def get_job(job_id: str, session: Session = Depends(get_session),
            _acct: OperatorAccount = Depends(current_account)) -> dict:
    if not _valid_id(job_id):
        raise HTTPException(422, "invalid job id")
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    return job_dict(session, job, with_steps=True)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, session: Session = Depends(get_session),
               operator: OperatorAccount = Depends(require_operator)) -> dict:
    if not _valid_id(job_id):
        raise HTTPException(422, "invalid job id")
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    if job.state in ("completed", "failed", "cancelled"):
        raise HTTPException(409, f"the job is already {job.state}")
    job.started_by = job.started_by or f"operator:{operator.username}"
    runtime.cancel(session, job)
    from ..models import AuditEvent

    session.add(AuditEvent(
        assessment_id=job.assessment_id, actor=f"operator:{operator.username}",
        action="job_cancel", decision="allow",
        detail={"job_id": job.id, "was_running": job.state == "running"}))
    session.commit()
    return job_dict(session, job)


@router.post("/jobs/{job_id}/requeue")
def requeue_job(job_id: str, session: Session = Depends(get_session),
                operator: OperatorAccount = Depends(require_operator)) -> dict:
    """Re-queue a failed or cancelled job. Used after a restart."""
    if not _valid_id(job_id):
        raise HTTPException(422, "invalid job id")
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    if job.state not in ("failed", "cancelled"):
        raise HTTPException(409, f"a job in state {job.state} can not be re-queued")
    runtime.requeue(session, job, actor=f"operator:{operator.username}")
    runtime.dispatch()
    return job_dict(session, job)


# ---------------------------------------------------------------- workers ---

@router.get("/workers")
def list_workers(session: Session = Depends(get_session),
                 _acct: OperatorAccount = Depends(current_account)) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    rows = session.execute(select(Worker).order_by(Worker.created_at)).scalars().all()
    items = [worker_dict(w, now) for w in rows]
    return {
        "items": items,
        "total": len(items),
        "online": sum(1 for w in items if w["online"]),
        "busy": sum(1 for w in items if w["online"] and w["state"] == "busy"),
        "concurrency": concurrency(session),
        "offline_after_seconds": OFFLINE_AFTER_SECONDS,
    }
