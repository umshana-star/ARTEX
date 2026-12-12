"""Assessments & scope API.

Endpoints:
  POST   /assessments                      create (draft, operator-only)
  GET    /assessments                       list (any account)
  GET    /assessments/{id}                  detail (any account)
  POST   /assessments/{id}/authorize        attach signed authorization + activate (operator-only)
  POST   /assessments/{id}/scope-check      deterministic authorize() gate (read-only, any account)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record_decision
from ..auth.deps import current_account, require_operator
from ..authorization import (
    Action,
    AuthorizationRecord,
    ScopeEntry,
    authorize,
    scope_hash,
)
from ..db import get_session
from ..models import (
    Assessment,
    AssessmentStatus,
    AuditEvent,
    Authorization,
    OperatorAccount,
    Target,
    TargetKind,
)
from ..schemas import (
    AssessmentCreate,
    AssessmentOut,
    AuthorizationIn,
    ScopeCheckIn,
    ScopeCheckOut,
    TargetIn,
)

router = APIRouter(prefix="/assessments", tags=["assessments"])


def _to_out(a: Assessment) -> AssessmentOut:
    return AssessmentOut(
        id=a.id,
        name=a.name,
        status=a.status.value,
        created_at=a.created_at,
        targets=[TargetIn(kind=t.kind.value, value=t.value) for t in a.targets],
        authorized=a.authorization is not None,
    )


def _scope_entries(a: Assessment) -> list[ScopeEntry]:
    return [ScopeEntry(kind=t.kind.value, value=t.value) for t in a.targets]


def _auth_record(a: Assessment) -> AuthorizationRecord | None:
    if a.authorization is None:
        return None
    return AuthorizationRecord(
        approved_by=a.authorization.approved_by,
        approved_at=a.authorization.approved_at,
        intensity=a.authorization.intensity,
        expires_at=a.authorization.expires_at,
        status="running" if a.status == AssessmentStatus.running else "authorized",
    )


@router.post("", response_model=AssessmentOut, status_code=201)
def create_assessment(payload: AssessmentCreate, session: Session = Depends(get_session),
                      operator: OperatorAccount = Depends(require_operator)):
    assessment = Assessment(name=payload.name, status=AssessmentStatus.draft)
    for t in payload.targets:
        assessment.targets.append(Target(kind=TargetKind(t.kind), value=t.value))
    session.add(assessment)
    session.flush()
    session.add(AuditEvent(
        assessment_id=assessment.id, actor=f"operator:{operator.username}",
        action="create_assessment", decision="allow",
        detail={"operator_id": operator.id,
                "targets": [t.value for t in assessment.targets]}))
    session.commit()
    return _to_out(assessment)


@router.get("", response_model=list[AssessmentOut])
def list_assessments(session: Session = Depends(get_session),
                     _acct: OperatorAccount = Depends(current_account)):
    rows = session.execute(select(Assessment)).scalars().all()
    return [_to_out(a) for a in rows]


@router.get("/{assessment_id}", response_model=AssessmentOut)
def get_assessment(assessment_id: str, session: Session = Depends(get_session),
                   _acct: OperatorAccount = Depends(current_account)):
    a = session.get(Assessment, assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")
    return _to_out(a)


@router.post("/{assessment_id}/authorize", response_model=AssessmentOut)
def authorize_assessment(
    assessment_id: str, payload: AuthorizationIn, session: Session = Depends(get_session),
    operator: OperatorAccount = Depends(require_operator),
):
    a = session.get(Assessment, assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")
    if not a.targets:
        raise HTTPException(400, "cannot authorize an assessment with no targets (empty scope)")
    if a.authorization is not None:
        raise HTTPException(409, "assessment already authorized")

    # Identity is server-derived; the request schema forbids an approved_by field.
    a.authorization = Authorization(
        approved_by=f"operator:{operator.username}",
        operator_id=operator.id,
        intensity=payload.intensity,
        expires_at=payload.expires_at,
        scope_hash=scope_hash(_scope_entries(a)),
        notes=payload.notes,
    )
    a.status = AssessmentStatus.authorized
    session.add(AuditEvent(
        assessment_id=a.id, actor=f"operator:{operator.username}",
        action="authorize_assessment", decision="allow",
        detail={"operator_id": operator.id, "intensity": payload.intensity,
                "scope_hash": a.authorization.scope_hash}))
    session.add(a)
    session.commit()
    return _to_out(a)


@router.post("/{assessment_id}/scope-check", response_model=ScopeCheckOut)
def scope_check(
    assessment_id: str, payload: ScopeCheckIn, session: Session = Depends(get_session),
    acct: OperatorAccount = Depends(current_account),
):
    a = session.get(Assessment, assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")

    action = Action(
        description="scope-check",
        target=payload.target,
        intensity=payload.intensity,
        mutating=payload.mutating,
    )
    decision = authorize(action, _auth_record(a), _scope_entries(a))
    record_decision(session, decision, assessment_id=a.id, actor=f"account:{acct.username}")
    return ScopeCheckOut(
        allowed=decision.allowed,
        reason=decision.reason,
        checks=decision.checks,
        matched_scope=(
            {"kind": decision.matched_scope.kind, "value": decision.matched_scope.value}
            if decision.matched_scope
            else None
        ),
    )
