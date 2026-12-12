"""Background run queue (Phase 5).

A job is a row in `jobs`. `create_job` queues it; `dispatch` claims queued jobs up
to the saved `workers.concurrency` and runs each in a daemon thread. Tests and the
e2e script call `claim_jobs` / `execute_job` directly, so no thread timing is
needed to prove the behaviour.

Runners never run inside a request. They write their own progress and their own
step trace, and they check `cancel_requested` at each checkpoint.
"""
from __future__ import annotations

import datetime as dt
import threading
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import settings_store
from ..db import SessionLocal
from ..models import AuditEvent, Job, JobStep, ModelCall, Worker, _now
from . import runners

Progress = Callable[[int, str], None]
Cancelled = Callable[[], bool]


# --------------------------------------------------------------- creation ---

def create_job(session: Session, *, job_type: str, assessment_id: str | None,
               target: str = "", params: dict | None = None,
               actor: str = "operator") -> Job:
    job = Job(assessment_id=assessment_id, type=job_type, target=target,
              params=params or {}, started_by=actor, state="queued")
    session.add(job)
    session.flush()
    session.add(AuditEvent(
        assessment_id=assessment_id, actor=actor, action=f"job_create:{job_type}",
        decision="allow", detail={"job_id": job.id, "target": target}))
    session.commit()
    return job


def add_step(session: Session, job: Job, *, role: str, name: str, state: str = "ok",
             detail: dict | None = None, prompt_tokens: int = 0,
             completion_tokens: int = 0, cost_usd: float = 0.0) -> JobStep:
    step = JobStep(
        job_id=job.id, index_no=len(job.steps), role=role, name=name, state=state,
        detail=detail or {}, prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens, cost_usd=cost_usd,
        started_at=dt.datetime.now(dt.timezone.utc),
        finished_at=dt.datetime.now(dt.timezone.utc),
    )
    session.add(step)
    session.flush()
    return step


# ---------------------------------------------------------------- budget ---

def budget_block(session: Session, assessment_id: str | None) -> str | None:
    """Return a reason string when the saved budget caps stop a run."""
    b = settings_store.budgets(session)
    now = dt.datetime.now(dt.timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month = float(session.execute(
        select(func.coalesce(func.sum(ModelCall.cost_usd), 0.0))
        .where(ModelCall.created_at >= start)).scalar_one() or 0.0)
    cap = float(b.get("monthly_usd", 0.0))
    if month >= cap:
        return f"monthly budget reached (${month:.4f} of ${cap:.2f})"
    if assessment_id:
        per = float(session.execute(
            select(func.coalesce(func.sum(ModelCall.cost_usd), 0.0))
            .where(ModelCall.assessment_id == assessment_id)).scalar_one() or 0.0)
        per_cap = float(b.get("per_assessment_usd", 0.0))
        if per >= per_cap:
            return f"assessment budget reached (${per:.4f} of ${per_cap:.2f})"
    return None


# ---------------------------------------------------------------- workers ---

def worker_upsert(session: Session, name: str, *, role: str, state: str,
                  job_id: str | None = None, note: str = "") -> Worker:
    w = session.execute(select(Worker).where(Worker.name == name)).scalar_one_or_none()
    if w is None:
        w = Worker(name=name, role=role)
        session.add(w)
    w.role = role
    w.state = state
    w.current_job_id = job_id
    w.note = note
    w.last_heartbeat = dt.datetime.now(dt.timezone.utc)
    session.flush()
    return w


# -------------------------------------------------------------- lifecycle ---

def claim_jobs(session: Session, limit: int | None = None) -> list[str]:
    """Claim queued jobs up to the saved concurrency. Returns their ids.

    A claimed job moves to `running` in the same transaction, so two dispatchers
    can not start the same job.
    """
    cap = limit if limit is not None else settings_store.concurrency(session)
    running = session.execute(
        select(func.count(Job.id)).where(Job.state == "running")).scalar_one()
    slots = max(0, cap - int(running))
    if slots == 0:
        return []
    queued = session.execute(
        select(Job).where(Job.state == "queued").order_by(Job.created_at)).scalars().all()
    claimed = []
    for job in queued[:slots]:
        job.state = "running"
        job.started_at = dt.datetime.now(dt.timezone.utc)
        job.progress = max(job.progress, 1)
        job.progress_detail = "claimed"
        claimed.append(job.id)
    session.commit()
    return claimed


def cancel(session: Session, job: Job) -> Job:
    if job.state == "queued":
        job.state = "cancelled"
        job.finished_at = dt.datetime.now(dt.timezone.utc)
        job.progress_detail = "cancelled before it started"
    elif job.state == "running":
        job.cancel_requested = True
        job.progress_detail = "cancel requested"
    session.commit()
    return job


def execute_job(job_id: str) -> None:
    """Run one claimed job to a terminal state. Owns its DB session."""
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None or job.state != "running":
            return
        runner = runners.RUNNERS.get(job.type)
        worker_name = f"{job.type}-worker-{job.id[:6]}"
        role = "worker"
        worker_upsert(session, worker_name, role=role, state="busy",
                      job_id=job.id, note=f"{job.type} run")
        job.progress = 5
        job.progress_detail = "started"
        session.commit()

        def progress(value: int, detail: str) -> None:
            job.progress = max(0, min(100, int(value)))
            job.progress_detail = detail[:300]
            worker_upsert(session, worker_name, role=role, state="busy",
                          job_id=job.id, note=detail)
            session.commit()

        def cancelled() -> bool:
            session.refresh(job)
            return bool(job.cancel_requested)

        try:
            if runner is None:
                raise RuntimeError(f"no runner for job type {job.type!r}")
            runner(session, job, progress, cancelled)
            session.refresh(job)
            if job.state == "running":
                job.state = "cancelled" if job.cancel_requested else "completed"
                job.progress = 100
                job.finished_at = dt.datetime.now(dt.timezone.utc)
                session.commit()
        except Exception as exc:  # noqa: BLE001 — the failure is the job's result
            session.rollback()
            job = session.get(Job, job_id)
            if job is not None:
                job.state = "failed"
                job.error = str(exc)[:4000]
                job.finished_at = dt.datetime.now(dt.timezone.utc)
                job.progress_detail = "failed"
                session.add(AuditEvent(
                    assessment_id=job.assessment_id, actor=f"worker:{worker_name}",
                    action=f"job_failed:{job.type}", decision="deny",
                    detail={"job_id": job.id, "error": str(exc)[:500]}))
                session.commit()
        finally:
            session.expire_all()
            worker = session.execute(
                select(Worker).where(Worker.name == worker_name)).scalar_one_or_none()
            job = session.get(Job, job_id)
            if worker is not None:
                worker.state = "idle"
                worker.current_job_id = None
                worker.last_heartbeat = dt.datetime.now(dt.timezone.utc)
                if job is not None and job.state == "completed":
                    worker.jobs_done += 1
                elif job is not None and job.state in ("failed", "cancelled"):
                    worker.jobs_failed += 1
                session.commit()


INTERRUPTED_REASON = (
    "the runner restarted while this job was running, so its work was interrupted; "
    "re-queue it to run again")


def recover_interrupted(session: Session | None = None) -> list[str]:
    """Mark jobs left `running` by a dead runner as failed, with a clear reason.

    Runs once at startup. A queued job is already a row, so it survives a restart
    on its own. Only a job that was mid-flight needs this: nothing is executing it
    any more, and pretending it still runs would hide the loss.
    """
    own = session is None
    s = session or SessionLocal()
    try:
        rows = s.execute(select(Job).where(Job.state == "running")).scalars().all()
        now = dt.datetime.now(dt.timezone.utc)
        for job in rows:
            job.state = "failed"
            job.error = INTERRUPTED_REASON
            job.finished_at = now
            job.progress_detail = "interrupted by a restart"
            s.add(AuditEvent(
                assessment_id=job.assessment_id, actor="system:startup",
                action="job_interrupted", decision="deny",
                detail={"job_id": job.id, "type": job.type,
                        "reason": INTERRUPTED_REASON}))
        busy = s.execute(select(Worker).where(Worker.state == "busy")).scalars().all()
        for worker in busy:
            worker.state = "idle"
            worker.current_job_id = None
            worker.note = "reset at startup; the runner restarted"
        s.commit()
        return [j.id for j in rows]
    finally:
        if own:
            s.close()


def requeue(session: Session, job: Job, *, actor: str) -> Job:
    """Put a failed or cancelled job back in the queue, unchanged otherwise."""
    if job.state not in ("failed", "cancelled"):
        raise ValueError(f"a job in state {job.state!r} can not be re-queued")
    job.state = "queued"
    job.error = ""
    job.progress = 0
    job.progress_detail = "re-queued"
    job.started_at = None
    job.finished_at = None
    job.cancel_requested = False
    session.add(AuditEvent(
        assessment_id=job.assessment_id, actor=actor, action="job_requeue",
        decision="allow", detail={"job_id": job.id, "type": job.type}))
    session.commit()
    return job


AUTO_DISPATCH = True


def dispatch() -> list[str]:
    """Claim and run queued jobs in daemon threads. Returns started job ids."""
    if not AUTO_DISPATCH:
        return []
    with SessionLocal() as session:
        ids = claim_jobs(session)
    for job_id in ids:
        threading.Thread(target=execute_job, args=(job_id,), daemon=True,
                         name=f"artex-job-{job_id[:6]}").start()
    return ids
