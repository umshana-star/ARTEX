"""Product read API (Phase 3).

One place for the browser app to read assessment data. Every route needs a
session (operator or reviewer). Nothing here invents data: if a source does not
exist yet (for example a worker registry) the field is absent from the response.

Shapes are pinned by the models at the bottom of this file.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import engine, get_session
from ..models import (
    Asset,
    Assessment,
    AuditEvent,
    Authorization,
    Confidence,
    DiscoveryJob,
    Evidence,
    Finding,
    Report,
    RetestAttempt,
    Severity,
    Target,
)
from ..auth.deps import current_account

router = APIRouter(prefix="/api", tags=["product"], dependencies=[Depends(current_account)])

ID = r"^[0-9a-f]{32}$"
MAX_PAGE_SIZE = 100


# ---------------------------------------------------------------- helpers ----

def _iso(value: dt.datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.isoformat()


def _get_or_404(session: Session, model, ident: str, what: str):
    row = session.get(model, ident)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return row


def _target_scope_status(a: Assessment, now: dt.datetime) -> str:
    auth = a.authorization
    if auth is None:
        return "draft"
    if auth.expires_at is not None:
        expires = auth.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=dt.timezone.utc)
        if expires < now:
            return "expired"
    return "authorized"


def _authorization_out(auth: Authorization | None) -> dict | None:
    if auth is None:
        return None
    return {
        "id": auth.id,
        "approved_by": auth.approved_by,
        "approved_at": _iso(auth.approved_at),
        "expires_at": _iso(auth.expires_at),
        "intensity": auth.intensity,
        "scope_hash": auth.scope_hash,
    }


def _assessment_last_activity(session: Session, assessment_id: str) -> str | None:
    last = session.execute(
        select(func.max(AuditEvent.created_at)).where(AuditEvent.assessment_id == assessment_id)
    ).scalar()
    return _iso(last)


def _scope_values(session: Session) -> set[str]:
    """Every target value that belongs to an authorized assessment."""
    rows = session.execute(
        select(Target.value)
        .join(Assessment, Target.assessment_id == Assessment.id)
        .join(Authorization, Authorization.assessment_id == Assessment.id)
    ).scalars().all()
    return {v.lower() for v in rows}


def _asset_scope_status(asset: Asset, scope_values: set[str]) -> str:
    ref = (asset.scope_ref or "").lower()
    if not ref:
        return "unknown"
    for candidate in (ref, asset.value.lower()):
        if candidate in scope_values:
            return "in_scope"
        # host-style assets: foo.example.com under the authorized example.com
        parts = candidate.split(".")
        for i in range(1, len(parts) - 1):
            if ".".join(parts[i:]) in scope_values:
                return "in_scope"
    return "out_of_scope"


def _finding_verified(f: Finding) -> bool:
    """Verified means a human confirmed the finding (Phase 4).

    The engine's `confidence` value is still written and still returned, but it
    no longer decides the verification state.
    """
    return (f.verification_status or "unverified") == "confirmed"


def _reports(session: Session, limit: int | None = None) -> list[dict]:
    """Stored report records, newest first (Phase 4).

    A report exists only after it was generated; the list never invents one from
    findings. The download links serve the stored content.
    """
    stmt = select(Report).order_by(Report.generated_at.desc())
    if limit is not None:
        stmt = stmt.limit(limit)
    out: list[dict] = []
    for r in session.execute(stmt).scalars().all():
        a = session.get(Assessment, r.assessment_id)
        out.append({
            "id": r.id,
            "type": r.type,
            "assessment_id": r.assessment_id,
            "assessment_name": a.name if a else None,
            "target": r.target or None,
            "created_at": _iso(r.generated_at),
            "generated_by": r.generated_by,
            "format": r.format,
            "summary": r.summary or {},
            "download_url": f"/api/reports/{r.id}/download?format=html",
            "json_url": f"/api/reports/{r.id}/download?format=json",
        })
    return out


# ---------------------------------------------------------------- models -----

class HealthOut(BaseModel):
    database: str
    ai_providers_configured: bool
    ai_mode: str
    disk_writable: bool


class ActivityItem(BaseModel):
    id: str
    created_at: str | None
    actor: str
    action: str
    decision: str
    assessment_id: str | None = None
    detail: dict = Field(default_factory=dict)


class OverviewOut(BaseModel):
    runs_active: int
    runs_completed: int
    authorized_targets: int
    assets: int
    findings_total: int
    findings_by_severity: dict[str, int]
    findings_verified: int
    findings_unverified: int
    recent_activity: list[ActivityItem]
    latest_reports: list[dict]
    health: HealthOut


class TargetItem(BaseModel):
    id: str
    kind: str
    value: str
    assessment_id: str
    assessment_name: str
    scope_status: str
    authorization: dict | None = None
    last_activity: str | None = None


class TargetDetail(TargetItem):
    assets: list["AssetItem"] = Field(default_factory=list)


class TargetListOut(BaseModel):
    items: list[TargetItem]
    total: int
    page: int
    page_size: int


class AssetItem(BaseModel):
    id: str
    kind: str
    value: str
    target: str | None = None
    target_id: str | None = None
    assessment_id: str
    scope_ref: str
    scope_status: str
    confidence: str
    discovered_at: str | None = None
    findings_count: int = 0


class AssetDetail(AssetItem):
    attributes: dict = Field(default_factory=dict)
    findings: list[dict] = Field(default_factory=list)


class AssetListOut(BaseModel):
    items: list[AssetItem]
    total: int
    page: int
    page_size: int


class GraphNode(BaseModel):
    id: str
    type: str
    label: str
    scope_status: str
    detail_url: str | None = None
    findings_count: int = 0


class GraphEdge(BaseModel):
    source: str
    target: str
    kind: str


class GraphOut(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    capped: bool
    generated_from: str


class FindingItem(BaseModel):
    id: str
    title: str
    severity: str
    confidence: str
    verified: bool
    engine: str
    asset_id: str | None = None
    asset_value: str | None = None
    target: str | None = None
    assessment_id: str
    scope_ref: str
    discovered_at: str | None = None
    verification_status: str = "unverified"
    verified_by: str = ""
    verified_at: str | None = None


class FindingDetail(FindingItem):
    description: str
    remediation: str
    evidence: list[dict] = Field(default_factory=list)
    retests: list[dict] = Field(default_factory=list)


class FindingsOut(BaseModel):
    items: list[FindingItem]
    total: int
    page: int
    page_size: int
    summary: dict


class ActivityOut(BaseModel):
    items: list[ActivityItem]
    total: int
    page: int
    page_size: int


class ReportsOut(BaseModel):
    items: list[dict]
    total: int


# ---------------------------------------------------------------- routes -----

@router.get("/overview", response_model=OverviewOut)
def overview(session: Session = Depends(get_session)) -> OverviewOut:
    settings = get_settings()

    runs_active = session.execute(
        select(func.count()).select_from(DiscoveryJob).where(DiscoveryJob.status == "running")
    ).scalar_one()
    runs_completed = session.execute(
        select(func.count()).select_from(DiscoveryJob).where(DiscoveryJob.status == "completed")
    ).scalar_one()

    authorized_targets = session.execute(
        select(func.count()).select_from(Target)
        .join(Authorization, Authorization.assessment_id == Target.assessment_id)
    ).scalar_one()

    assets = session.execute(select(func.count()).select_from(Asset)).scalar_one()

    severity_rows = session.execute(
        select(Finding.severity, func.count()).group_by(Finding.severity)
    ).all()
    by_severity = {level.value: 0 for level in Severity}
    for severity, count in severity_rows:
        by_severity[severity.value] = count

    verified = session.execute(
        select(func.count()).select_from(Finding)
        .where(Finding.verification_status == "confirmed")
    ).scalar_one()
    total = sum(by_severity.values())

    activity = session.execute(
        select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(8)
    ).scalars().all()

    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        database = "ok"
    except Exception:  # pragma: no cover - defensive
        database = "unreachable"

    disk_writable = True
    try:
        fd, path = tempfile.mkstemp(prefix=".artex-health-", dir=".")
        os.close(fd)
        os.remove(path)
    except OSError:
        disk_writable = False

    providers = bool(
        settings.anthropic_api_key
        or settings.modal_research_url
        or settings.modal_coder_url
        or settings.modal_reviewer_url
    )

    return OverviewOut(
        runs_active=runs_active,
        runs_completed=runs_completed,
        authorized_targets=authorized_targets,
        assets=assets,
        findings_total=total,
        findings_by_severity=by_severity,
        findings_verified=verified,
        findings_unverified=total - verified,
        recent_activity=[
            ActivityItem(
                id=e.id, created_at=_iso(e.created_at), actor=e.actor,
                action=e.action, decision=e.decision,
                assessment_id=e.assessment_id, detail=e.detail or {},
            )
            for e in activity
        ],
        latest_reports=_reports(session, limit=5),
        health=HealthOut(
            database=database,
            ai_providers_configured=providers,
            ai_mode=settings.ai_mode,
            disk_writable=disk_writable,
        ),
    )


@router.get("/targets", response_model=TargetListOut)
def list_targets(
    search: str | None = Query(default=None, max_length=200),
    scope: Literal["authorized", "expired", "draft"] | None = None,
    sort: Literal["value", "kind", "authorized_at"] = "value",
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    session: Session = Depends(get_session),
) -> TargetListOut:
    now = dt.datetime.now(dt.timezone.utc)
    stmt = select(Target).join(Assessment, Target.assessment_id == Assessment.id)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(or_(func.lower(Target.value).like(like),
                              func.lower(Assessment.name).like(like)))
    rows = session.execute(stmt).scalars().all()

    items: list[TargetItem] = []
    for t in rows:
        a = t.assessment
        status = _target_scope_status(a, now)
        if scope and status != scope:
            continue
        items.append(TargetItem(
            id=t.id, kind=t.kind.value, value=t.value,
            assessment_id=a.id, assessment_name=a.name,
            scope_status=status,
            authorization=_authorization_out(a.authorization),
            last_activity=_assessment_last_activity(session, a.id),
        ))

    def key(item: TargetItem):
        if sort == "authorized_at":
            return item.authorization["approved_at"] if item.authorization else ""
        if sort == "kind":
            return item.kind
        return item.value.lower()

    items.sort(key=key, reverse=(order == "desc"))
    total = len(items)
    start = (page - 1) * page_size
    return TargetListOut(items=items[start:start + page_size], total=total,
                         page=page, page_size=page_size)


@router.get("/targets/{target_id}", response_model=TargetDetail)
def get_target(target_id: str = Path(pattern=ID),
               session: Session = Depends(get_session)) -> TargetDetail:
    t = _get_or_404(session, Target, target_id, "target")
    a = t.assessment
    scope_values = _scope_values(session)
    assets = session.execute(
        select(Asset).where(Asset.assessment_id == a.id).order_by(Asset.value)
    ).scalars().all()
    counts = dict(session.execute(
        select(Finding.asset_id, func.count()).group_by(Finding.asset_id)
    ).all())
    asset_items = [_asset_item(session, asset, scope_values, counts) for asset in assets]
    base = TargetItem(
        id=t.id, kind=t.kind.value, value=t.value,
        assessment_id=a.id, assessment_name=a.name,
        scope_status=_target_scope_status(a, dt.datetime.now(dt.timezone.utc)),
        authorization=_authorization_out(a.authorization),
        last_activity=_assessment_last_activity(session, a.id),
    )
    return TargetDetail(**base.model_dump(), assets=asset_items)


def _asset_item(session: Session, asset: Asset, scope_values: set[str],
                finding_counts: dict | None = None) -> AssetItem:
    a = asset.assessment
    target = a.targets[0] if a.targets else None
    if finding_counts is None:
        finding_counts = {asset.id: session.execute(
            select(func.count()).select_from(Finding).where(Finding.asset_id == asset.id)
        ).scalar_one()}
    return AssetItem(
        id=asset.id, kind=asset.kind, value=asset.value,
        target=target.value if target else None,
        target_id=target.id if target else None,
        assessment_id=asset.assessment_id,
        scope_ref=asset.scope_ref,
        scope_status=_asset_scope_status(asset, scope_values),
        confidence=asset.confidence.value,
        discovered_at=_iso(asset.discovered_at),
        findings_count=finding_counts.get(asset.id, 0),
    )


@router.get("/assets", response_model=AssetListOut)
def list_assets(
    search: str | None = Query(default=None, max_length=200),
    scope: Literal["in_scope", "out_of_scope", "unknown"] | None = None,
    type: str | None = Query(default=None, max_length=64),
    sort: Literal["discovered_at", "value", "kind", "findings"] = "discovered_at",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    session: Session = Depends(get_session),
) -> AssetListOut:
    stmt = select(Asset)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(or_(func.lower(Asset.value).like(like),
                              func.lower(Asset.kind).like(like)))
    if type:
        stmt = stmt.where(Asset.kind == type)
    rows = session.execute(stmt).scalars().all()
    scope_values = _scope_values(session)
    counts = dict(session.execute(
        select(Finding.asset_id, func.count()).group_by(Finding.asset_id)
    ).all())

    items = [_asset_item(session, asset, scope_values, counts) for asset in rows]
    if scope:
        items = [i for i in items if i.scope_status == scope]

    def key(item: AssetItem):
        if sort == "findings":
            return item.findings_count
        if sort == "discovered_at":
            return item.discovered_at or ""
        if sort == "kind":
            return item.kind
        return item.value.lower()

    items.sort(key=key, reverse=(order == "desc"))
    total = len(items)
    start = (page - 1) * page_size
    return AssetListOut(items=items[start:start + page_size], total=total,
                        page=page, page_size=page_size)


@router.get("/assets/graph", response_model=GraphOut)
def asset_graph(
    limit: int = Query(default=200, ge=1, le=500),
    session: Session = Depends(get_session),
) -> GraphOut:
    """Target → asset graph built from the stored rows.

    There is no separate persisted graph yet. Nodes are the authorized targets
    and their discovered assets; edges link the two. The `generated_from` field
    says so, so the UI never presents it as an observed topology.
    """
    scope_values = _scope_values(session)
    targets = session.execute(select(Target).order_by(Target.value)).scalars().all()
    assets = session.execute(
        select(Asset).order_by(Asset.discovered_at.desc()).limit(limit)
    ).scalars().all()

    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    for t in targets:
        status = _target_scope_status(t.assessment, dt.datetime.now(dt.timezone.utc))
        nodes.append(GraphNode(
            id=f"target:{t.id}", type="target", label=t.value,
            scope_status="in_scope" if status == "authorized" else "out_of_scope",
            detail_url=f"/assets/{t.id}",
        ))

    counts = dict(session.execute(
        select(Finding.asset_id, func.count()).group_by(Finding.asset_id)
    ).all())
    for asset in assets:
        nodes.append(GraphNode(
            id=f"asset:{asset.id}", type="asset", label=asset.value,
            scope_status=_asset_scope_status(asset, scope_values),
            detail_url=f"/assets?asset={asset.id}",
            findings_count=counts.get(asset.id, 0),
        ))
        target = asset.assessment.targets[0] if asset.assessment.targets else None
        if target is not None:
            edges.append(GraphEdge(
                source=f"target:{target.id}", target=f"asset:{asset.id}", kind="scoped_to",
            ))

    return GraphOut(nodes=nodes, edges=edges,
                    capped=len(assets) >= limit,
                    generated_from="stored_targets_and_assets")


@router.get("/assets/{asset_id}", response_model=AssetDetail)
def get_asset(asset_id: str = Path(pattern=ID),
              session: Session = Depends(get_session)) -> AssetDetail:
    asset = _get_or_404(session, Asset, asset_id, "asset")
    base = _asset_item(session, asset, _scope_values(session))
    findings = session.execute(
        select(Finding).where(Finding.asset_id == asset.id).order_by(Finding.created_at.desc())
    ).scalars().all()
    return AssetDetail(
        **base.model_dump(),
        attributes=asset.attributes or {},
        findings=[{
            "id": f.id, "title": f.title, "severity": f.severity.value,
            "confidence": f.confidence.value, "verified": _finding_verified(f),
        } for f in findings],
    )


def _finding_item(session: Session, f: Finding) -> FindingItem:
    a = f.assessment
    target = a.targets[0] if a.targets else None
    return FindingItem(
        id=f.id, title=f.title, severity=f.severity.value,
        confidence=f.confidence.value, verified=_finding_verified(f),
        engine=f.engine, asset_id=f.asset_id,
        asset_value=f.asset.value if f.asset else None,
        target=target.value if target else None,
        assessment_id=f.assessment_id, scope_ref=f.scope_ref,
        discovered_at=_iso(f.created_at),
        verification_status=f.verification_status or "unverified",
        verified_by=f.verified_by or "",
        verified_at=_iso(f.verified_at),
    )


@router.get("/findings", response_model=FindingsOut)
def list_findings(
    search: str | None = Query(default=None, max_length=200),
    severity: Literal["info", "low", "medium", "high", "critical"] | None = None,
    verification: Literal["verified", "unverified"] | None = None,
    status: Literal["unverified", "confirmed", "rejected"] | None = None,
    assessment_id: str | None = Query(default=None, max_length=32),
    asset_id: str | None = Query(default=None, max_length=32),
    sort: Literal["discovered_at", "severity", "title"] = "discovered_at",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    session: Session = Depends(get_session),
) -> FindingsOut:
    stmt = select(Finding)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(or_(func.lower(Finding.title).like(like),
                              func.lower(Finding.engine).like(like)))
    if severity:
        stmt = stmt.where(Finding.severity == severity)
    if status:
        stmt = stmt.where(Finding.verification_status == status)
    if assessment_id:
        stmt = stmt.where(Finding.assessment_id == assessment_id)
    if asset_id:
        stmt = stmt.where(Finding.asset_id == asset_id)
    rows = session.execute(stmt).scalars().all()
    items = [_finding_item(session, f) for f in rows]
    if verification == "verified":
        items = [i for i in items if i.verified]
    elif verification == "unverified":
        items = [i for i in items if not i.verified]

    order_key = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
    if sort == "severity":
        items.sort(key=lambda i: order_key[i.severity], reverse=(order == "desc"))
    elif sort == "title":
        items.sort(key=lambda i: i.title.lower(), reverse=(order == "desc"))
    else:
        items.sort(key=lambda i: i.discovered_at or "", reverse=(order == "desc"))

    summary = {
        "total": len(items),
        "by_severity": {level: sum(1 for i in items if i.severity == level)
                        for level in order_key},
        "verified": sum(1 for i in items if i.verified),
        "unverified": sum(1 for i in items if not i.verified),
        "by_engine": {},
    }
    for i in items:
        summary["by_engine"][i.engine] = summary["by_engine"].get(i.engine, 0) + 1

    total = len(items)
    start = (page - 1) * page_size
    return FindingsOut(items=items[start:start + page_size], total=total,
                       page=page, page_size=page_size, summary=summary)


@router.get("/findings/{finding_id}", response_model=FindingDetail)
def get_finding(finding_id: str = Path(pattern=ID),
                session: Session = Depends(get_session)) -> FindingDetail:
    f = _get_or_404(session, Finding, finding_id, "finding")
    base = _finding_item(session, f)
    evidence = session.execute(
        select(Evidence).where(Evidence.finding_id == f.id).order_by(Evidence.created_at)
    ).scalars().all()
    retests = session.execute(
        select(RetestAttempt).where(RetestAttempt.finding_id == f.id)
        .order_by(RetestAttempt.requested_at.desc())
    ).scalars().all()
    return FindingDetail(
        **base.model_dump(), description=f.description, remediation=f.remediation,
        evidence=[{
            "id": e.id, "kind": e.kind, "summary": e.summary,
            "sha256": e.sha256, "redacted": bool(e.redacted),
            "created_at": _iso(e.created_at),
        } for e in evidence],
        retests=[{
            "id": r.id, "requested_at": _iso(r.requested_at),
            "requested_by": r.requested_by, "result": r.result,
            "completed_at": _iso(r.completed_at), "note": r.note,
        } for r in retests],
    )


@router.get("/activity", response_model=ActivityOut)
def list_activity(
    action: str | None = Query(default=None, max_length=120),
    actor: str | None = Query(default=None, max_length=200),
    decision: Literal["allow", "deny"] | None = None,
    date_from: dt.date | None = Query(default=None),
    date_to: dt.date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    session: Session = Depends(get_session),
) -> ActivityOut:
    stmt = select(AuditEvent)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if actor:
        stmt = stmt.where(func.lower(AuditEvent.actor).like(f"%{actor.lower()}%"))
    if decision:
        stmt = stmt.where(AuditEvent.decision == decision)
    if date_from:
        stmt = stmt.where(AuditEvent.created_at >= dt.datetime.combine(
            date_from, dt.time.min, tzinfo=dt.timezone.utc))
    if date_to:
        stmt = stmt.where(AuditEvent.created_at < dt.datetime.combine(
            date_to + dt.timedelta(days=1), dt.time.min, tzinfo=dt.timezone.utc))
    total = session.execute(
        select(func.count()).select_from(stmt.subquery())
    ).scalar_one()
    rows = session.execute(
        stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return ActivityOut(
        items=[ActivityItem(
            id=e.id, created_at=_iso(e.created_at), actor=e.actor, action=e.action,
            decision=e.decision, assessment_id=e.assessment_id, detail=e.detail or {},
        ) for e in rows],
        total=total, page=page, page_size=page_size,
    )


@router.get("/reports", response_model=ReportsOut)
def list_reports(session: Session = Depends(get_session)) -> ReportsOut:
    items = _reports(session)
    return ReportsOut(items=items, total=len(items))
