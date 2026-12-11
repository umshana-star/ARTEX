"""Job runners. Each one gets its own DB session and a progress callback.

Runners do the real work with the existing engines. They are honest about what
they could not do: a skipped step says why, and an error fails the job.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

from ..authorization import AuthorizationRecord, ScopeEntry
from ..models import Assessment, AuditEvent, Evidence, Finding, RetestAttempt
from . import jobs


# Injected probe backend for tests and the e2e script. Unset means the real
# (gate-guarded) live backend, exactly like the synchronous discovery route.
_backend_factory = None


def set_probe_backend(factory) -> None:
    global _backend_factory
    _backend_factory = factory


def clear_probe_backend() -> None:
    global _backend_factory
    _backend_factory = None


def _probe_backend():
    if _backend_factory is not None:
        return _backend_factory()
    from ..engines.discovery.probes import LiveProbeBackend

    return LiveProbeBackend()


def _authorization(a: Assessment) -> AuthorizationRecord | None:
    auth = a.authorization
    if auth is None:
        return None
    return AuthorizationRecord(
        approved_by=auth.approved_by, approved_at=auth.approved_at,
        intensity=auth.intensity, expires_at=auth.expires_at, status="authorized",
        operator_id=auth.operator_id, assessment_id=a.id)


def _scope(a: Assessment) -> list[ScopeEntry]:
    return [ScopeEntry(kind=getattr(t.kind, "value", str(t.kind)), value=t.value)
            for t in a.targets]


# --------------------------------------------------------------- discovery ---

def run_discovery(session: Session, job, progress, cancelled) -> None:
    from ..engines.discovery.engine import DiscoveryParams, PublicSurfaceDiscoveryEngine

    a = session.get(Assessment, job.assessment_id)
    if a is None:
        raise RuntimeError("assessment not found")
    auth = _authorization(a)
    if auth is None:
        raise RuntimeError("assessment is not authorized")
    scope = _scope(a)
    if not scope:
        raise RuntimeError("assessment has no targets")
    if cancelled():
        return

    params = DiscoveryParams(**{k: v for k, v in job.params.items()
                                if k in DiscoveryParams.__dataclass_fields__})
    progress(15, f"discovery on {', '.join(t.value for t in a.targets)}")
    engine = PublicSurfaceDiscoveryEngine(_probe_backend())
    dj = engine.run_job(session, assessment_id=a.id, auth=auth, scope=scope,
                        params=params, run_id=job.id)
    if cancelled():
        return
    progress(90, "discovery finished")
    job.result = {"discovery_job_id": dj.id, "stats": dj.stats,
                  "status": dj.status, "note": dj.note}
    jobs.add_step(session, job, role="worker", name="discovery",
                  detail={"engine_job": dj.id, "stats": dj.stats})
    session.add(AuditEvent(
        assessment_id=a.id, actor=f"job:{job.id}", action="discovery_run",
        decision="allow", detail={"job_id": job.id, "engine_job": dj.id,
                                  "assets": dj.stats.get("assets", 0),
                                  "findings": dj.stats.get("findings", 0)}))
    session.commit()


# ----------------------------------------------------------------- retest ---
# A retest re-evaluates the finding's stored evidence. It does not touch the
# target again, so it can only report "failed" (the recorded exposure still
# stands) or "error" (there is no evidence to re-evaluate). That limit is
# written into the attempt note and the evidence row.

def run_retest(session: Session, job, progress, cancelled) -> None:
    attempt = session.get(RetestAttempt, job.params.get("retest_id", ""))
    if attempt is None:
        raise RuntimeError("retest attempt not found")
    finding = session.get(Finding, attempt.finding_id)
    if finding is None:
        raise RuntimeError("finding not found")

    progress(30, f"re-evaluating evidence for {finding.title[:60]}")
    if cancelled():
        return

    evidence = list(finding.evidence)
    data = [e.data for e in evidence]
    still_present = any(
        d.get("present") is True or d.get("unauthorized_access") is True
        or d.get("status") == 200 for d in data
    )
    if not evidence:
        attempt.result = "error"
        attempt.note = ("No stored evidence to re-evaluate. A live retest needs a "
                        "verifier run, which this run path does not perform.")
    elif still_present:
        attempt.result = "failed"
        attempt.note = ("Re-evaluated the stored evidence: the recorded exposure is still "
                        "present in the evidence. The target was not contacted again.")
        finding.evidence.append(Evidence(
            kind="retest", summary="Retest re-evaluated stored evidence",
            data={"retest_id": attempt.id, "job_id": job.id,
                  "result": attempt.result, "source": "retest",
                  "evidence_rows": len(evidence)},
            sha256="", provenance={"job_id": job.id}))
    else:
        attempt.result = "error"
        attempt.note = "Stored evidence does not show a reproducible exposure."
    attempt.completed_at = dt.datetime.now(dt.timezone.utc)
    job.result = {"retest_id": attempt.id, "finding_id": finding.id,
                  "result": attempt.result, "note": attempt.note}
    jobs.add_step(session, job, role="worker", name="retest",
                  detail={"result": attempt.result, "evidence_rows": len(evidence)})
    session.add(AuditEvent(
        assessment_id=finding.assessment_id, actor=f"job:{job.id}",
        action="retest_executed", decision="allow",
        detail={"job_id": job.id, "retest_id": attempt.id,
                "finding_id": finding.id, "result": attempt.result}))
    session.commit()
    progress(90, f"retest result: {attempt.result}")


# ----------------------------------------------------------------- trinity ---

def run_trinity(session: Session, job, progress, cancelled) -> None:
    from ..trinity.service import execute_plan_job

    execute_plan_job(session, job, progress, cancelled)


RUNNERS = {
    "discovery": run_discovery,
    "retest": run_retest,
    "trinity": run_trinity,
}
