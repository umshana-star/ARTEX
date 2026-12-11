"""Phase 6 API: the traffic inspector.

`GET /api/traffic` lists captured exchanges with filters, sort and pagination.
`GET /api/traffic/summary` gives per-target volume and status counts.
`GET /api/traffic/{id}` returns one full record: headers, decrypted bodies,
timings and the linked finding.

Reads are open to any signed-in account (operator and reviewer). Bodies are held
as AES-GCM envelopes; a wrong key gives a clear 409, never a garbled body.
"""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth.deps import current_account
from ..db import get_session
from ..models import Assessment, AuditEvent, Finding, HttpExchange, OperatorAccount
from ..security.crypto import DecryptionError

router = APIRouter(prefix="/api/traffic", tags=["phase6"])


def _iso(value: dt.datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.isoformat()


def _status_class(status: int | None) -> str | None:
    if status is None:
        return None
    return f"{status // 100}xx"


def _parse_class(value: str | None) -> list[int]:
    """Accept 2, 2xx, 200-299, or a comma list of those."""
    if not value:
        return []
    codes: list[int] = []
    for part in value.split(","):
        part = part.strip().lower()
        if not part:
            continue
        if "-" in part:
            low, _, high = part.partition("-")
            try:
                codes.extend(range(int(low), int(high) + 1))
            except ValueError:
                continue
        elif part.endswith("xx"):
            base = part[0]
            if base.isdigit():
                start = int(base) * 100
                codes.extend(range(start, start + 100))
        elif part.isdigit():
            codes.append(int(part))
    return codes


def _filters(target: str | None, run: str | None, host: str | None,
             method: str | None, status_class: str | None, search: str | None,
             from_date: dt.datetime | None, to_date: dt.datetime | None,
             assessment_id: str | None) -> list:
    where = []
    if target:
        where.append(HttpExchange.target == target)
    if assessment_id:
        where.append(HttpExchange.assessment_id == assessment_id)
    if run:
        where.append(or_(HttpExchange.run_id == run,
                         HttpExchange.discovery_job_id == run))
    if host:
        where.append(HttpExchange.host == host)
    if method:
        where.append(func.upper(HttpExchange.method) == method.upper())
    codes = _parse_class(status_class)
    if codes:
        where.append(HttpExchange.response_status.in_(codes))
    if search:
        like = f"%{search.lower()}%"
        where.append(or_(func.lower(HttpExchange.url).like(like),
                         func.lower(HttpExchange.host).like(like)))
    if from_date is not None:
        where.append(HttpExchange.created_at >= from_date)
    if to_date is not None:
        where.append(HttpExchange.created_at <= to_date)
    return where


# A list view never touches an encrypted body, so a rotated or missing key can
# not break the whole inspector: only opening one record fails, and it says why.
LIST_COLUMNS = (
    HttpExchange.id, HttpExchange.method, HttpExchange.url,
    HttpExchange.host, HttpExchange.target, HttpExchange.response_status,
    HttpExchange.duration_ms, HttpExchange.created_at, HttpExchange.run_id,
    HttpExchange.discovery_job_id, HttpExchange.assessment_id,
    HttpExchange.finding_id, HttpExchange.error,
    HttpExchange.request_body_capped, HttpExchange.response_body_capped,
)


def _list_item(row) -> dict:
    return {
        "id": row.id, "method": row.method, "url": row.url, "host": row.host,
        "target": row.target, "status": row.response_status,
        "status_class": _status_class(row.response_status),
        "duration_ms": row.duration_ms, "created_at": _iso(row.created_at),
        "run_id": row.run_id or None,
        "discovery_job_id": row.discovery_job_id or None,
        "assessment_id": row.assessment_id,
        "finding_id": row.finding_id,
        "error": row.error or None,
        "request_body_capped": bool(row.request_body_capped),
        "response_body_capped": bool(row.response_body_capped),
    }


SORTS = {
    "started": HttpExchange.created_at,
    "duration": HttpExchange.duration_ms,
    "status": HttpExchange.response_status,
    "method": HttpExchange.method,
    "url": HttpExchange.url,
}


@router.get("")
def list_exchanges(
    target: str | None = Query(default=None, max_length=300),
    run: str | None = Query(default=None, max_length=32),
    host: str | None = Query(default=None, max_length=300),
    method: str | None = Query(default=None, max_length=12),
    status_class: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=200),
    assessment_id: str | None = Query(default=None, max_length=32),
    from_date: dt.datetime | None = Query(default=None, alias="from"),
    to_date: dt.datetime | None = Query(default=None, alias="to"),
    sort: Literal["started", "-started", "duration", "-duration", "status",
                  "-status", "method", "-method", "url", "-url"] = "started",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    session: Session = Depends(get_session),
    _acct: OperatorAccount = Depends(current_account),
) -> dict:
    where = _filters(target, run, host, method, status_class, q,
                     from_date, to_date, assessment_id)
    total = int(session.execute(
        select(func.count(HttpExchange.id)).where(*where)).scalar_one())
    descending = sort.startswith("-") or sort == "started"
    column = SORTS[sort.lstrip("-")]
    order = column.desc() if descending else column.asc()
    rows = session.execute(
        select(*LIST_COLUMNS).where(*where).order_by(order, HttpExchange.id)
        .offset((page - 1) * page_size).limit(page_size)).all()
    return {
        "items": [_list_item(r) for r in rows],
        "total": total, "page": page, "page_size": page_size,
        "showing": len(rows),
        "filters": {"target": target, "run": run, "host": host,
                    "method": method, "status_class": status_class, "q": q,
                    "assessment_id": assessment_id, "from": _iso(from_date),
                    "to": _iso(to_date), "sort": sort},
    }


@router.get("/summary")
def traffic_summary(
    target: str | None = Query(default=None, max_length=300),
    assessment_id: str | None = Query(default=None, max_length=32),
    run: str | None = Query(default=None, max_length=32),
    session: Session = Depends(get_session),
    _acct: OperatorAccount = Depends(current_account),
) -> dict:
    where = _filters(target, run, None, None, None, None, None, None, assessment_id)
    rows = session.execute(
        select(HttpExchange.target, HttpExchange.host,
               HttpExchange.response_status, HttpExchange.duration_ms,
               HttpExchange.error, HttpExchange.created_at)
        .where(*where).order_by(HttpExchange.created_at.desc())).all()
    buckets: dict[str, dict] = {}
    for row in rows:
        key = row.target or row.host or "unknown"
        b = buckets.setdefault(key, {
            "target": key, "exchanges": 0, "status_2xx": 0, "status_3xx": 0,
            "status_4xx": 0, "status_5xx": 0, "errors": 0, "hosts": set(),
            "total_duration_ms": 0, "last_seen": None})
        b["exchanges"] += 1
        b["hosts"].add(row.host)
        b["total_duration_ms"] += row.duration_ms or 0
        cls = _status_class(row.response_status)
        if cls in ("2xx", "3xx", "4xx", "5xx"):
            b[f"status_{cls}"] += 1
        if row.error:
            b["errors"] += 1
        if b["last_seen"] is None:
            b["last_seen"] = row.created_at

    items = []
    for b in buckets.values():
        hosts = sorted(h for h in b.pop("hosts") if h)
        total_duration = b.pop("total_duration_ms")
        b["hosts"] = hosts
        b["avg_duration_ms"] = (
            int(total_duration / b["exchanges"]) if b["exchanges"] else 0)
        b["last_seen"] = _iso(b["last_seen"])
        items.append(b)
    items.sort(key=lambda x: x["exchanges"], reverse=True)
    return {"items": items, "total_exchanges": len(rows), "targets": len(items)}


@router.get("/{exchange_id}")
def get_exchange(exchange_id: str, session: Session = Depends(get_session),
                 _acct: OperatorAccount = Depends(current_account)) -> dict:
    try:
        row = session.get(HttpExchange, exchange_id)
        if row is None:
            raise HTTPException(404, "exchange not found")
        request_body = row.request_body
        response_body = row.response_body
    except DecryptionError as exc:
        session.rollback()
        session.add(AuditEvent(
            assessment_id=None, actor=f"account:{_acct.username}",
            action="traffic_decrypt_failed", decision="deny",
            detail={"exchange_id": exchange_id, "reason": str(exc)[:300]}))
        session.commit()
        raise HTTPException(409, (
            "this record can not be decrypted with the active evidence key; it was "
            "written with a different key. Restore the key or rotate the rows")) from exc
    finding = session.get(Finding, row.finding_id) if row.finding_id else None
    assessment = session.get(Assessment, row.assessment_id) if row.assessment_id else None

    return {
        **_list_item(row),
        "assessment_name": assessment.name if assessment else None,
        "request": {
            "method": row.method, "url": row.url,
            "headers": row.request_headers or {},
            "body": request_body,
            "body_size": row.request_body_size,
            "body_capped": bool(row.request_body_capped),
            "body_omitted": bool(row.request_body_omitted),
        },
        "response": {
            "status": row.response_status,
            "status_class": _status_class(row.response_status),
            "headers": row.response_headers or {},
            "body": response_body,
            "body_size": row.response_body_size,
            "body_capped": bool(row.response_body_capped),
            "body_omitted": bool(row.response_body_omitted),
        },
        "timing": {"duration_ms": row.duration_ms, "started_at": _iso(row.created_at)},
        "finding": ({"id": finding.id, "title": finding.title,
                     "severity": finding.severity.value,
                     "verification_status": finding.verification_status}
                    if finding else None),
        "redacted": True,
        "encrypted": True,
    }
