"""Phase 4 API: verification/retests, stored reports, settings and usage.

Only safe settings are readable. Secrets are write-only: they are encrypted with
AES-GCM and returned as a masked hint, never as a value.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import record_decision  # noqa: F401  (kept for signature parity)
from ..auth.deps import current_account, require_operator
from ..config import get_settings
from ..db import get_session
from ..engines.accesscontrol.report import build_report, render_html
from ..models import (
    Assessment,
    AuditEvent,
    BudgetState,
    Finding,
    ModelCall,
    OperatorAccount,
    Report,
    RetestAttempt,
    SecretSetting,
    AppSetting,
)
from ..security.secrets import encrypt_secret, hint_for

router = APIRouter(prefix="/api", tags=["phase4"])

ID = r"^[0-9a-f]{32}$"
SETTING_GROUPS = ("ai_providers", "workers", "budgets", "approval_policy",
                  "scope_rules", "noise_profile")


# ---------------------------------------------------------------- settings ---

class AIProfile(BaseModel):
    model_config = {"extra": "forbid", "validate_default": True}
    name: str = Field(min_length=1, max_length=64)
    provider: Literal["offline", "claude", "modal", "openai_compatible"]
    base_url: str | None = Field(default=None, max_length=500)
    model: str = Field(min_length=1, max_length=120)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _endpoint_rules(cls, value: str | None, info):
        provider = info.data.get("provider")
        if provider in ("modal", "openai_compatible") and not value:
            raise ValueError("base_url is required for this provider")
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("base_url must start with http:// or https://")
        return value


class WorkersIn(BaseModel):
    model_config = {"extra": "forbid"}
    concurrency: int = Field(ge=1, le=16)


class BudgetsIn(BaseModel):
    model_config = {"extra": "forbid"}
    monthly_usd: float = Field(ge=0, le=10_000)
    per_assessment_usd: float = Field(ge=0, le=10_000)
    max_tokens_per_task: int = Field(ge=1, le=200_000)
    max_tasks_per_run: int = Field(ge=1, le=100)


class ApprovalPolicyIn(BaseModel):
    model_config = {"extra": "forbid"}
    require_operator_for_writes: bool
    require_confirmation: bool
    allowed_intensities: list[Literal["passive", "safe", "validated"]] = Field(min_length=1)


class ScopeRulesIn(BaseModel):
    model_config = {"extra": "forbid"}
    default_intensity: Literal["passive", "safe", "validated"]
    deny_private_ranges: bool
    allowed_ports: list[int] = Field(min_length=1, max_length=100)
    max_targets: int = Field(ge=1, le=1000)

    @field_validator("allowed_ports")
    @classmethod
    def _ports(cls, value: list[int]) -> list[int]:
        if any(p < 1 or p > 65535 for p in value):
            raise ValueError("ports must be between 1 and 65535")
        return sorted(set(value))


class NoiseProfileIn(BaseModel):
    model_config = {"extra": "forbid"}
    level: Literal["low", "medium", "high"]
    rate_limit_per_second: float = Field(ge=0, le=100)
    timeout_seconds: int = Field(ge=1, le=120)


class SettingsIn(BaseModel):
    model_config = {"extra": "forbid"}
    ai_providers: list[AIProfile] | None = None
    workers: WorkersIn | None = None
    budgets: BudgetsIn | None = None
    approval_policy: ApprovalPolicyIn | None = None
    scope_rules: ScopeRulesIn | None = None
    noise_profile: NoiseProfileIn | None = None
    secrets: dict[str, str] | None = None

    @field_validator("secrets")
    @classmethod
    def _secret_names(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        for name, secret in value.items():
            if not name.replace("_", "").isalnum() or not (2 <= len(name) <= 64):
                raise ValueError(f"invalid secret name: {name}")
            if len(secret) < 8 or len(secret) > 500:
                raise ValueError(f"secret {name} must be 8–500 characters")
        return value


DEFAULTS: dict[str, dict] = {
    "ai_providers": {"items": []},
    "workers": {"concurrency": 2},
    "budgets": {"monthly_usd": 100.0, "per_assessment_usd": 20.0,
                "max_tokens_per_task": 4000, "max_tasks_per_run": 20},
    "approval_policy": {"require_operator_for_writes": True,
                        "require_confirmation": True,
                        "allowed_intensities": ["passive", "safe"]},
    "scope_rules": {"default_intensity": "safe", "deny_private_ranges": True,
                    "allowed_ports": [80, 443], "max_targets": 20},
    "noise_profile": {"level": "low", "rate_limit_per_second": 2.0,
                      "timeout_seconds": 10},
}


def _settings_payload(session: Session) -> dict:
    out: dict = {}
    for key in SETTING_GROUPS:
        row = session.get(AppSetting, key)
        out[key] = row.value if row is not None and row.value else DEFAULTS[key]
    if out["ai_providers"] and "items" in out["ai_providers"]:
        out["ai_providers"] = out["ai_providers"]["items"]
    out["secrets"] = [
        {"name": s.name, "set": True, "hint": s.hint, "updated_at": s.updated_at.isoformat()}
        for s in session.execute(select(SecretSetting).order_by(SecretSetting.name)).scalars()
    ]
    return out


def _field_errors(exc: ValidationError) -> dict[str, str]:
    errors: dict[str, str] = {}
    for item in exc.errors():
        loc = ".".join(str(p) for p in item.get("loc", []) if p != "__root__")
        errors[loc or "body"] = item.get("msg", "invalid value")
    return errors


@router.get("/settings")
def get_settings_endpoint(session: Session = Depends(get_session),
                          _acct: OperatorAccount = Depends(current_account)) -> dict:
    return _settings_payload(session)


@router.put("/settings")
def put_settings(payload: SettingsIn, session: Session = Depends(get_session),
                 operator: OperatorAccount = Depends(require_operator)):
    data = payload.model_dump(exclude_none=True)
    secrets_in = data.pop("secrets", None)
    now = dt.datetime.now(dt.timezone.utc)

    changed = {}
    for key, value in data.items():
        if key == "ai_providers":
            value = {"items": value}
        session.merge(AppSetting(key=key, value=value, updated_at=now,
                                 updated_by=operator.username))
        changed[key] = value
    if secrets_in:
        for name, value in secrets_in.items():
            row = session.get(SecretSetting, name) or SecretSetting(name=name)
            row.ciphertext = encrypt_secret(value)
            row.hint = hint_for(value)
            row.updated_at = now
            row.updated_by = operator.username
            session.merge(row)
        changed["secrets"] = sorted(secrets_in)

    session.add(AuditEvent(
        assessment_id=None, actor=f"operator:{operator.username}",
        action="update_settings", decision="allow",
        detail={"operator_id": operator.id, "groups": sorted(changed),
                "secret_names": sorted(secrets_in or {})}))
    session.commit()
    return {**_settings_payload(session), "updated": sorted(changed)}


# ------------------------------------------------------------------- usage ---

def _month_start() -> dt.datetime:
    now = dt.datetime.now(dt.timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@router.get("/usage")
def usage(session: Session = Depends(get_session),
          _acct: OperatorAccount = Depends(current_account)) -> dict:
    start = _month_start()

    def totals(where=None) -> dict:
        stmt = select(
            func.count(ModelCall.id),
            func.coalesce(func.sum(ModelCall.prompt_tokens), 0),
            func.coalesce(func.sum(ModelCall.completion_tokens), 0),
            func.coalesce(func.sum(ModelCall.cost_usd), 0.0),
        )
        if where is not None:
            stmt = stmt.where(where)
        calls, prompt, completion, cost = session.execute(stmt).one()
        return {"calls": int(calls), "prompt_tokens": int(prompt),
                "completion_tokens": int(completion), "cost_usd": round(float(cost), 6)}

    month = totals(ModelCall.created_at >= start)
    overall = totals()

    by_role = []
    for role, calls, cost in session.execute(
        select(ModelCall.role, func.count(ModelCall.id), func.coalesce(func.sum(ModelCall.cost_usd), 0.0))
        .where(ModelCall.created_at >= start).group_by(ModelCall.role).order_by(ModelCall.role)
    ).all():
        by_role.append({"role": role, "calls": int(calls), "cost_usd": round(float(cost), 6)})

    by_model = []
    for model, calls, prompt, completion, cost in session.execute(
        select(ModelCall.model, func.count(ModelCall.id),
               func.coalesce(func.sum(ModelCall.prompt_tokens), 0),
               func.coalesce(func.sum(ModelCall.completion_tokens), 0),
               func.coalesce(func.sum(ModelCall.cost_usd), 0.0))
        .where(ModelCall.created_at >= start).group_by(ModelCall.model).order_by(ModelCall.model)
    ).all():
        by_model.append({"model": model, "calls": int(calls),
                         "prompt_tokens": int(prompt),
                         "completion_tokens": int(completion),
                         "cost_usd": round(float(cost), 6)})

    budgets = _settings_payload(session)["budgets"]
    counter = session.get(BudgetState, dt.datetime.now(dt.timezone.utc).strftime("%Y-%m"))

    return {
        "month": start.strftime("%Y-%m"),
        "month_totals": month,
        "all_time_totals": overall,
        "by_role": by_role,
        "by_model": by_model,
        "budget": {
            "monthly_cap_usd": float(budgets["monthly_usd"]),
            "per_assessment_cap_usd": float(budgets["per_assessment_usd"]),
            "spent_month_usd": month["cost_usd"],
            "counter_month_usd": round(float(counter.spent_usd), 6) if counter else 0.0,
            "remaining_usd": round(max(0.0, float(budgets["monthly_usd"]) - month["cost_usd"]), 6),
        },
    }


# ------------------------------------------------- verification + retests ----

def _finding_or_404(session: Session, finding_id: str) -> Finding:
    f = session.get(Finding, finding_id)
    if f is None:
        raise HTTPException(404, "finding not found")
    return f


class VerificationIn(BaseModel):
    model_config = {"extra": "forbid"}
    status: Literal["confirmed", "rejected", "unverified"]
    note: str = Field(default="", max_length=2000)


@router.post("/findings/{finding_id}/verification")
def set_verification(finding_id: str, payload: VerificationIn,
                     session: Session = Depends(get_session),
                     operator: OperatorAccount = Depends(require_operator)) -> dict:
    if not (len(finding_id) == 32 and all(c in "0123456789abcdef" for c in finding_id)):
        raise HTTPException(422, "invalid finding id")
    f = _finding_or_404(session, finding_id)
    now = dt.datetime.now(dt.timezone.utc)
    f.verification_status = payload.status
    f.verified_by = f"operator:{operator.username}" if payload.status != "unverified" else ""
    f.verified_at = now if payload.status != "unverified" else None
    session.add(AuditEvent(
        assessment_id=f.assessment_id, actor=f"operator:{operator.username}",
        action=f"verification_{payload.status}", decision="allow",
        detail={"operator_id": operator.id, "finding_id": f.id, "note": payload.note}))
    session.commit()
    return {"finding_id": f.id, "verification_status": f.verification_status,
            "verified_by": f.verified_by, "verified_at": f.verified_at.isoformat() if f.verified_at else None}


class RetestIn(BaseModel):
    model_config = {"extra": "forbid"}
    note: str = Field(default="", max_length=2000)


@router.post("/findings/{finding_id}/retests", status_code=201)
def request_retest(finding_id: str, payload: RetestIn,
                   session: Session = Depends(get_session),
                   operator: OperatorAccount = Depends(require_operator)) -> dict:
    if not (len(finding_id) == 32 and all(c in "0123456789abcdef" for c in finding_id)):
        raise HTTPException(422, "invalid finding id")
    f = _finding_or_404(session, finding_id)
    attempt = RetestAttempt(finding_id=f.id, requested_by=f"operator:{operator.username}",
                            result="pending", note=payload.note)
    session.add(attempt)
    session.add(AuditEvent(
        assessment_id=f.assessment_id, actor=f"operator:{operator.username}",
        action="request_retest", decision="allow",
        detail={"operator_id": operator.id, "finding_id": f.id,
                "retest_id": attempt.id, "note": payload.note}))
    session.commit()
    return {"id": attempt.id, "finding_id": f.id, "requested_at": attempt.requested_at.isoformat(),
            "requested_by": attempt.requested_by, "result": attempt.result, "note": attempt.note}


# ----------------------------------------------------------------- reports ---

class GenerateIn(BaseModel):
    model_config = {"extra": "forbid"}
    assessment_id: str
    type: Literal["access_control"] = "access_control"


def _report_item(session: Session, r: Report) -> dict:
    a = session.get(Assessment, r.assessment_id)
    return {
        "id": r.id, "type": r.type, "assessment_id": r.assessment_id,
        "assessment_name": a.name if a else None, "target": r.target,
        "created_at": r.generated_at.isoformat() if r.generated_at else None,
        "generated_at": r.generated_at.isoformat() if r.generated_at else None,
        "generated_by": r.generated_by, "format": r.format,
        "summary": r.summary or {},
        "download_url": f"/api/reports/{r.id}/download?format=html",
        "json_url": f"/api/reports/{r.id}/download?format=json",
    }


@router.post("/reports/generate", status_code=201)
def generate_report(payload: GenerateIn, session: Session = Depends(get_session),
                    operator: OperatorAccount = Depends(require_operator)) -> dict:
    a = session.get(Assessment, payload.assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")
    report = build_report(session, a.id)
    html = render_html(report)
    record = Report(
        assessment_id=a.id, type=payload.type,
        target=a.targets[0].value if a.targets else "",
        generated_by=f"operator:{operator.username}",
        format="html+json",
        content_html=html,
        content_json=json.dumps(report, default=str),
        summary=report.get("summary", {}),
    )
    session.add(record)
    session.add(AuditEvent(
        assessment_id=a.id, actor=f"operator:{operator.username}",
        action="generate_report", decision="allow",
        detail={"operator_id": operator.id, "report_id": record.id,
                "type": payload.type}))
    session.commit()
    return _report_item(session, record)


@router.get("/reports/{report_id}")
def get_report(report_id: str, session: Session = Depends(get_session),
               _acct: OperatorAccount = Depends(current_account)) -> dict:
    r = session.get(Report, report_id)
    if r is None:
        raise HTTPException(404, "report not found")
    return _report_item(session, r)


@router.get("/reports/{report_id}/download")
def download_report(report_id: str, format: Literal["html", "json"] = Query(default="html"),
                    session: Session = Depends(get_session),
                    _acct: OperatorAccount = Depends(current_account)) -> Response:
    r = session.get(Report, report_id)
    if r is None:
        raise HTTPException(404, "report not found")
    if format == "json":
        return Response(content=r.content_json, media_type="application/json",
                        headers={"content-disposition": f'attachment; filename="report-{r.id}.json"'})
    return Response(content=r.content_html, media_type="text/html",
                    headers={"content-disposition": f'attachment; filename="report-{r.id}.html"'})
