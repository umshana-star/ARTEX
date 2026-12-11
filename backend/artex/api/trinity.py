"""Phase 5 API: Trinity plans and runs.

`POST /api/trinity/plan` may return a refusal. A refusal is a normal answer with
`status: "refused"`, a written reason and no intents. Nothing runs from it.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.settings_profiles import router_for_session
from ..auth.deps import current_account, require_operator
from ..db import get_session
from ..models import Assessment, Job, OperatorAccount, TrinityPlan
from ..runtime import jobs as runtime
from ..trinity.service import approve_plan, build_plan, start_run
from .jobs import job_dict

router = APIRouter(prefix="/api/trinity", tags=["trinity"])


def plan_dict(plan: TrinityPlan) -> dict:
    return {
        "id": plan.id, "assessment_id": plan.assessment_id,
        "objective": plan.objective, "target": plan.target or None,
        "status": plan.status, "intents": plan.intents or [],
        "refusal": plan.refusal or None, "rationale": plan.rationale or None,
        "created_by": plan.created_by,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "job_id": plan.job_id,
    }


class PlanIn(BaseModel):
    model_config = {"extra": "forbid"}
    assessment_id: str = Field(min_length=32, max_length=32)
    objective: str = Field(min_length=3, max_length=2000)
    target: str = Field(default="", max_length=300)


class RunIn(BaseModel):
    model_config = {"extra": "forbid"}
    plan_id: str = Field(min_length=32, max_length=32)
    intent_ids: list[str] = Field(default_factory=list, max_length=50)


@router.get("/plan")
def list_plans(assessment_id: str | None = Query(default=None),
               session: Session = Depends(get_session),
               _acct: OperatorAccount = Depends(current_account)) -> dict:
    stmt = select(TrinityPlan).order_by(TrinityPlan.created_at.desc()).limit(20)
    if assessment_id:
        stmt = stmt.where(TrinityPlan.assessment_id == assessment_id)
    plans = session.execute(stmt).scalars().all()
    return {"items": [plan_dict(p) for p in plans], "total": len(plans)}


@router.post("/plan", status_code=201)
def create_plan(payload: PlanIn, session: Session = Depends(get_session),
                operator: OperatorAccount = Depends(require_operator)) -> dict:
    if session.get(Assessment, payload.assessment_id) is None:
        raise HTTPException(404, "assessment not found")
    router_ = router_for_session(session)
    plan = build_plan(
        session, assessment_id=payload.assessment_id, objective=payload.objective,
        target=payload.target, actor=f"operator:{operator.username}", router=router_)
    out = plan_dict(plan)
    if plan.status != "refused":
        from ..settings_store import approval_policy

        out["requires_approval"] = bool(approval_policy(session).get("require_confirmation", True))
    return out


@router.post("/runs", status_code=201)
def start_run_endpoint(payload: RunIn, session: Session = Depends(get_session),
                       operator: OperatorAccount = Depends(require_operator)) -> dict:
    plan = session.get(TrinityPlan, payload.plan_id)
    if plan is None:
        raise HTTPException(404, "plan not found")
    if plan.status == "refused":
        raise HTTPException(409, "a refused plan can not run")
    try:
        approve_plan(session, plan_id=plan.id, actor=f"operator:{operator.username}",
                     intent_ids=payload.intent_ids or None)
        job = start_run(session, plan=plan, actor=f"operator:{operator.username}")
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    runtime.dispatch()
    return {"plan": plan_dict(plan), "job": job_dict(session, job)}


@router.get("/runs/{job_id}")
def get_run(job_id: str, session: Session = Depends(get_session),
            _acct: OperatorAccount = Depends(current_account)) -> dict:
    if not (len(job_id) == 32 and all(c in "0123456789abcdef" for c in job_id)):
        raise HTTPException(422, "invalid run id")
    job = session.get(Job, job_id)
    if job is None or job.type != "trinity":
        raise HTTPException(404, "trinity run not found")
    out = job_dict(session, job, with_steps=True)
    roles: dict[str, list] = {"planner": [], "worker": [], "verifier": []}
    for step in out["steps"]:
        roles.setdefault(step["role"], []).append(step)
    out["traces"] = roles
    out["usage"] = {
        "prompt_tokens": sum(s["prompt_tokens"] for s in out["steps"]),
        "completion_tokens": sum(s["completion_tokens"] for s in out["steps"]),
        "cost_usd": round(sum(s["cost_usd"] for s in out["steps"]), 6),
        "steps": len(out["steps"]),
    }
    plan_id = (job.params or {}).get("plan_id")
    plan = session.get(TrinityPlan, plan_id) if plan_id else None
    out["plan"] = plan_dict(plan) if plan else None
    return out
