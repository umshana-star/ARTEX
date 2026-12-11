"""HTTP exchange capture (Phase 6).

Every outbound HTTP request the platform makes to a target is written as one
`http_exchanges` row: run, target, method, full URL, request headers, request
body, response status, response headers, response body, timing and timestamp.

Order of work is fixed: redact, then cap, then encrypt. A secret never reaches
the database, and a body is capped with its original size recorded, so a capped
row never looks complete.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from .evidence.redaction import MASK, redact_headers, redact_string, redact_url
from .models import HttpExchange

REQUEST_BODY_CAP = 16 * 1024
RESPONSE_BODY_CAP = 64 * 1024
# Bodies with more than this share of control bytes are treated as binary and
# only their size is kept.
_PRINTABLE_MIN = 0.85


def _looks_binary(text_value: str) -> bool:
    if not text_value:
        return False
    sample = text_value[:1024]
    printable = sum(1 for ch in sample if ch.isprintable() or ch in "\r\n\t")
    return (printable / len(sample)) < _PRINTABLE_MIN


def _cap(value: str | None, cap: int) -> tuple[str | None, int, bool]:
    """Return (capped text, original size in bytes, was it capped)."""
    if value is None:
        return None, 0, False
    raw = value.encode("utf-8", errors="replace")
    if len(raw) <= cap:
        return value, len(raw), False
    return raw[:cap].decode("utf-8", errors="ignore"), len(raw), True


def _body_text(body) -> str | None:
    if body is None:
        return None
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    if not isinstance(body, str):
        import json

        body = json.dumps(body, default=str, indent=2)
    return body


def _prepare_body(body, cap: int) -> tuple[str | None, int, bool, bool]:
    """Redact a body, then cap it. Returns (text, size, capped, omitted)."""
    text_value = _body_text(body)
    if text_value is None:
        return None, 0, False, False
    redacted = redact_string(text_value)
    if _looks_binary(redacted):
        return None, len(redacted.encode("utf-8", errors="replace")), False, True
    text_value, size, capped = _cap(redacted, cap)
    return text_value, size, capped, False


def record_exchange(
    session: Session,
    *,
    assessment_id: str | None,
    target: str = "",
    method: str = "GET",
    url: str,
    run_id: str = "",
    discovery_job_id: str = "",
    finding_id: str | None = None,
    request_headers: dict | None = None,
    request_body=None,
    response_status: int | None = None,
    response_headers: dict | None = None,
    response_body=None,
    duration_ms: int = 0,
    error: str | None = None,
) -> HttpExchange:
    """Write one redacted, capped, encrypted exchange row. Never raises on content."""
    safe_url = redact_url(url)
    parts = urlsplit(url)
    host = parts.hostname or ""

    req_text, req_size, req_capped, req_omitted = _prepare_body(
        request_body, REQUEST_BODY_CAP)
    res_text, res_size, res_capped, res_omitted = _prepare_body(
        response_body, RESPONSE_BODY_CAP)

    row = HttpExchange(
        assessment_id=assessment_id,
        run_id=run_id or "",
        discovery_job_id=discovery_job_id or "",
        finding_id=finding_id,
        target=target or host,
        host=host,
        method=(method or "GET").upper()[:12],
        url=safe_url[:2000],
        request_headers=redact_headers(dict(request_headers or {})),
        request_body=req_text,
        request_body_size=req_size,
        request_body_capped=bool(req_capped),
        request_body_omitted=bool(req_omitted),
        response_status=response_status,
        response_headers=redact_headers(dict(response_headers or {})),
        response_body=res_text,
        response_body_size=res_size,
        response_body_capped=bool(res_capped),
        response_body_omitted=bool(res_omitted),
        duration_ms=max(0, int(duration_ms or 0)),
        error=(error or "")[:2000],
        created_at=dt.datetime.now(dt.timezone.utc),
    )
    session.add(row)
    session.flush()
    return row


def body_sha256(text_value: str | None) -> str:
    if text_value is None:
        return ""
    return hashlib.sha256(text_value.encode("utf-8", errors="replace")).hexdigest()


__all__ = [
    "MASK", "REQUEST_BODY_CAP", "RESPONSE_BODY_CAP", "body_sha256",
    "record_exchange",
]
