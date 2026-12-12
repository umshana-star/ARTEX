"""Discovery API — initiate and inspect public attack-surface discovery jobs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.deps import current_account, require_operator
from ..db import get_session
from ..engines.discovery import LiveProbeBackend, ProbeBackend
from ..engines.discovery.engine import DiscoveryParams, PublicSurfaceDiscoveryEngine
from ..models import (Asset, AuditEvent, Confidence, DiscoveryJob, Evidence, Finding,
                      OperatorAccount)
from ..schemas import AssetOut, DiscoveryStartIn, FindingOut, JobOut
from .ai import get_router as get_asri_router
from .assessments import _auth_record, _scope_entries
from ..models import Assessment

router = APIRouter(tags=["discovery"])


def get_probe_backend() -> ProbeBackend:
    """Default live backend. Overridden in tests with a synthetic backend."""
    return LiveProbeBackend()


def _params_from(payload: DiscoveryStartIn) -> DiscoveryParams:
    base = DiscoveryParams()
    return DiscoveryParams(
        subdomains=payload.subdomains if payload.subdomains is not None else base.subdomains,
        ports=payload.ports if payload.ports is not None else base.ports,
        api_doc_paths=payload.api_doc_paths if payload.api_doc_paths is not None else base.api_doc_paths,
        sensitive_paths=payload.sensitive_paths if payload.sensitive_paths is not None else base.sensitive_paths,
        extra_hosts=payload.extra_hosts,
        max_requests=payload.max_requests,
        min_interval_s=payload.min_interval_s,
        request_timeout_s=payload.request_timeout_s,
        intensity_cap=payload.intensity_cap,
        run_asri=payload.run_asri,
        asri_max_findings=payload.asri_max_findings,
    )


@router.post("/assessments/{assessment_id}/discovery", response_model=JobOut, status_code=201)
def start_discovery(
    assessment_id: str,
    payload: DiscoveryStartIn,
    session: Session = Depends(get_session),
    backend: ProbeBackend = Depends(get_probe_backend),
    operator: OperatorAccount = Depends(require_operator),
):
    a = session.get(Assessment, assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")
    if a.authorization is None:
        raise HTTPException(409, "assessment is not authorized; authorize before discovery")

    params = _params_from(payload)
    asri = get_asri_router() if params.run_asri else None
    engine = PublicSurfaceDiscoveryEngine(backend, router=asri)
    job = engine.run_job(
        session,
        assessment_id=a.id,
        auth=_auth_record(a),
        scope=_scope_entries(a),
        params=params,
    )
    session.add(AuditEvent(
        assessment_id=a.id, actor=f"operator:{operator.username}",
        action="start_discovery", decision="allow",
        detail={"operator_id": operator.id, "job_id": job.id,
                "intensity_cap": params.intensity_cap}))
    session.commit()

    # Phase 5: a synchronous run also leaves a job record, so the Operations
    # page shows one timeline for both sync and background runs.
    import datetime as _dt

    from ..runtime import jobs as runtime

    record = runtime.create_job(
        session, job_type="discovery", assessment_id=a.id,
        target=a.targets[0].value if a.targets else "",
        params={"mode": "sync"}, actor=f"operator:{operator.username}")
    record.state = "completed"
    record.progress = 100
    record.started_at = job.started_at
    record.finished_at = _dt.datetime.now(_dt.timezone.utc)
    record.progress_detail = "completed in the request"
    record.result = {"discovery_job_id": job.id, "stats": job.stats}
    runtime.add_step(session, record, role="worker", name="discovery (sync)",
                     detail={"engine_job": job.id, "stats": job.stats})
    session.commit()
    return job


@router.get("/assessments/{assessment_id}/discovery", response_model=list[JobOut])
def list_jobs(assessment_id: str, session: Session = Depends(get_session),
              _acct: OperatorAccount = Depends(current_account)):
    rows = session.execute(
        select(DiscoveryJob).where(DiscoveryJob.assessment_id == assessment_id)
    ).scalars().all()
    return list(rows)


@router.get("/discovery/{job_id}", response_model=JobOut)
def get_job(job_id: str, session: Session = Depends(get_session),
            _acct: OperatorAccount = Depends(current_account)):
    job = session.get(DiscoveryJob, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    return job


@router.get("/discovery/{job_id}/assets", response_model=list[AssetOut])
def job_assets(job_id: str, session: Session = Depends(get_session),
               _acct: OperatorAccount = Depends(current_account)):
    rows = session.execute(select(Asset).where(Asset.job_id == job_id)).scalars().all()
    return list(rows)


@router.get("/discovery/{job_id}/findings", response_model=list[FindingOut])
def job_findings(job_id: str, session: Session = Depends(get_session),
                 _acct: OperatorAccount = Depends(current_account)):
    rows = session.execute(select(Finding).where(Finding.job_id == job_id)).scalars().all()
    return list(rows)


@router.post("/discovery/{job_id}/analyze")
def analyze_job(job_id: str, session: Session = Depends(get_session),
                operator: OperatorAccount = Depends(require_operator)):
    """Run ASRI independent analysis over a job's exposed/suspected findings.

    Advisory only — never elevates a finding to 'verified'.
    """
    from ..ai.asri import compare

    job = session.get(DiscoveryJob, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    asri = get_asri_router()
    findings = session.execute(
        select(Finding).where(
            Finding.job_id == job_id,
            Finding.confidence.in_([Confidence.exposed, Confidence.discovered]),
        )
    ).scalars().all()

    results = []
    for f in findings:
        ev = [e.summary for e in f.evidence if e.kind != "asri_analysis"]
        cmp = compare(asri, f.title, evidence=ev, assessment_id=job.assessment_id)
        session.add(Evidence(
            finding_id=f.id, kind="asri_analysis",
            summary=f"ASRI advisory verdict: {cmp.verdict} (advisory only)",
            data={"verdict": cmp.verdict, "agreement": cmp.agreement,
                  "advisory_confidence": cmp.advisory_confidence,
                  "additional_tests": cmp.additional_tests, "note": cmp.note,
                  "source": "asri"},
            sha256="",
        ))
        results.append({
            "finding_id": f.id, "title": f.title, "confidence": f.confidence.value,
            "asri_verdict": cmp.verdict, "advisory_confidence": cmp.advisory_confidence,
            "additional_tests": cmp.additional_tests, "note": cmp.note,
        })
    session.commit()
    return {"job_id": job_id, "analyzed": len(results), "results": results}
