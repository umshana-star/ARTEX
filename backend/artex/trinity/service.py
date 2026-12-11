"""Trinity planner, worker execution and verification."""
from __future__ import annotations

import datetime as dt
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import settings_store
from ..authorization import ScopeEntry, in_scope
from ..models import (
    Assessment,
    AuditEvent,
    Finding,
    Job,
    TrinityPlan,
)
from ..runtime import jobs
from ..runtime.runners import _authorization, _probe_backend, _scope

HOST_RE = re.compile(r"\b([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+)\b",
                     re.IGNORECASE)

TOOLS = {
    "discovery": "Public-surface discovery over the authorized target.",
    "evidence_review": "Review stored evidence and record a verification decision.",
}


def _audit(session: Session, assessment_id: str | None, actor: str, action: str,
           decision: str, detail: dict) -> None:
    session.add(AuditEvent(assessment_id=assessment_id, actor=actor, action=action,
                           decision=decision, detail=detail))


def mentioned_hosts(objective: str) -> list[str]:
    found = []
    for match in HOST_RE.finditer(objective or ""):
        host = match.group(1).lower().rstrip(".")
        if host not in found:
            found.append(host)
    return found


def _in_scope(value: str, scope: list[ScopeEntry]) -> bool:
    return in_scope(value, scope) is not None


# ------------------------------------------------------------------ planner ---

def build_plan(session: Session, *, assessment_id: str, objective: str,
               target: str, actor: str, router=None) -> TrinityPlan:
    a = session.get(Assessment, assessment_id)
    if a is None:
        raise ValueError("assessment not found")
    scope = _scope(a)
    if not scope:
        raise ValueError("assessment has no targets")

    plan = TrinityPlan(assessment_id=a.id, objective=objective.strip(), target=target,
                       created_by=actor, status="proposed")
    session.add(plan)
    session.flush()

    # 1. Scope gate, deterministic and before any AI call.
    outside = [h for h in mentioned_hosts(objective) if not _in_scope(h, scope)]
    if target and not _in_scope(target, scope):
        outside.append(target)
    if outside:
        plan.status = "refused"
        plan.refusal = (
            "Refused: the objective names " + ", ".join(sorted(set(outside))) +
            ", which is not in the authorized scope (" +
            ", ".join(t.value for t in a.targets) + "). Nothing was planned or run.")
        _audit(session, a.id, actor, "trinity_plan_refused", "deny",
               {"plan_id": plan.id, "outside_scope": sorted(set(outside))})
        session.commit()
        return plan

    # 2. Recorded work, so the plan does not repeat it.
    recorded_findings = session.execute(
        select(Finding).where(Finding.assessment_id == a.id)).scalars().all()
    recorded = {(f.scope_ref or "").lower() for f in recorded_findings}
    covered_discovery = {
        (j.target or "").lower()
        for j in session.execute(select(Job).where(
            Job.assessment_id == a.id, Job.type == "discovery",
            Job.state.in_(("completed", "running")))).scalars()
    }

    intents: list[dict] = []
    skipped: list[dict] = []
    primary = target.strip().lower() or (a.targets[0].value.lower() if a.targets else "")

    def add(tool: str, intent_target: str, why: str, requires_approval: bool) -> None:
        intents.append({
            "id": uuid.uuid4().hex[:12],
            "tool": tool,
            "target": intent_target,
            "why": why,
            "scope_check": f"in_scope: {intent_target} is inside the authorized targets",
            "requires_approval": requires_approval,
        })

    policy = settings_store.approval_policy(session)
    needs_approval = bool(policy.get("require_confirmation", True))

    if primary and primary in covered_discovery:
        skipped.append({"tool": "discovery", "target": primary,
                        "reason": "a discovery run is already recorded for this target"})
    elif primary:
        add("discovery", primary, "No completed discovery run is recorded for this target.",
            needs_approval)

    target_findings = [f for f in recorded_findings
                       if (f.scope_ref or "").lower() == primary]
    unreviewed = [f for f in target_findings if f.verification_status == "unverified"]
    if target_findings and not unreviewed:
        skipped.append({"tool": "evidence_review", "target": primary,
                        "reason": "every recorded finding for this target is already reviewed"})
    else:
        add("evidence_review", primary,
            "Confirm or reject recorded findings from their stored evidence.",
            needs_approval)

    # 3. AI drafts the rationale. It proposes wording only, never execution.
    cost = 0.0
    rationale = ""
    block = jobs.budget_block(session, a.id)
    if block:
        plan.status = "refused"
        plan.refusal = f"Refused: budget check failed before planning ({block})."
        _audit(session, a.id, actor, "trinity_plan_refused", "deny",
               {"plan_id": plan.id, "budget": block})
        session.commit()
        return plan
    # Commit the plan rows first: the router writes its own ModelCall row on a
    # second connection, and SQLite allows only one writer at a time.
    plan.intents = intents
    plan.rationale = ""
    session.commit()

    if router is not None:
        prompt = (
            "Authorized targets: " + ", ".join(t.value for t in a.targets) +
            "\nOperator objective: " + objective.strip() +
            "\nProposed intents: " + "; ".join(f"{i['tool']} on {i['target']}" for i in intents) +
            "\nWrite one short sentence that justifies this plan. Do not add actions."
        )
        routed = router.route("lead", prompt, assessment_id=a.id, max_tokens=200)
        rationale = routed.response.text.strip()
        cost = routed.cost_usd

    plan.intents = intents
    plan.rationale = rationale
    _audit(session, a.id, actor, "trinity_plan_created", "allow",
           {"plan_id": plan.id, "intents": len(intents), "skipped": skipped,
            "cost_usd": cost})
    session.commit()
    return plan


# ------------------------------------------------------------------ approval ---

def approve_plan(session: Session, *, plan_id: str, actor: str,
                 intent_ids: list[str] | None = None) -> TrinityPlan:
    plan = session.get(TrinityPlan, plan_id)
    if plan is None:
        raise ValueError("plan not found")
    if plan.status == "refused":
        raise PermissionError("a refused plan can not be approved")
    chosen = [i for i in plan.intents if not intent_ids or i["id"] in intent_ids]
    if not chosen:
        raise ValueError("the approved plan has no intents")
    plan.intents = chosen
    plan.status = "approved"
    _audit(session, plan.assessment_id, actor, "trinity_plan_approved", "allow",
           {"plan_id": plan.id, "intents": [i["id"] for i in chosen]})
    session.commit()
    return plan


def start_run(session: Session, *, plan: TrinityPlan, actor: str) -> Job:
    if plan.status != "approved":
        raise PermissionError("the plan must be approved before it runs")
    target = plan.intents[0]["target"] if plan.intents else plan.target
    job = jobs.create_job(
        session, job_type="trinity", assessment_id=plan.assessment_id, target=target,
        params={"plan_id": plan.id, "approved_by": actor,
                "intent_ids": [i["id"] for i in plan.intents]},
        actor=actor)
    plan.job_id = job.id
    session.commit()
    return job


# ------------------------------------------------------------------- worker ---

def _checkpoint(cancelled) -> bool:
    return bool(cancelled())


def execute_plan_job(session: Session, job: Job, progress, cancelled) -> None:
    plan = session.get(TrinityPlan, job.params.get("plan_id", ""))
    if plan is None:
        raise RuntimeError("plan not found")

    policy = settings_store.approval_policy(session)
    approved_by = job.params.get("approved_by") or ""
    if policy.get("require_confirmation", True) and not approved_by:
        raise RuntimeError("approval policy requires an operator approval before a run")
    if not approved_by:
        raise RuntimeError("a run needs the identity of the approving operator")

    budget = jobs.budget_block(session, job.assessment_id)
    if budget:
        raise RuntimeError(f"budget stop: {budget}")

    a = session.get(Assessment, plan.assessment_id)
    scope = _scope(a) if a is not None else []
    chosen = [i for i in plan.intents if i["id"] in (job.params.get("intent_ids") or [])]

    jobs.add_step(session, job, role="planner", name="plan",
                  detail={"plan_id": plan.id, "intents": len(chosen),
                          "rationale": plan.rationale})
    _audit(session, plan.assessment_id, f"job:{job.id}", "trinity_planner", "allow",
           {"job_id": job.id, "plan_id": plan.id, "intents": len(chosen)})
    session.commit()

    if not scope:
        raise RuntimeError("assessment has no targets at run time")
    auth = _authorization(a)
    router = None
    try:
        from ..ai.settings_profiles import router_for_session

        router = router_for_session(session)
    except Exception:  # noqa: BLE001 — AI is optional; traces still record the step
        router = None

    results: list[dict] = []
    confirmed = 0
    rejected = 0
    index = 0
    for intent in chosen:
        index += 1
        if _checkpoint(cancelled):
            jobs.add_step(session, job, role="worker", name=intent["tool"],
                          state="skipped", detail={"reason": "cancelled"})
            break
        progress(10 + int(70 * index / max(1, len(chosen))),
                 f"{intent['tool']} on {intent['target']}")

        # Scope is re-checked at execution time, not trusted from planning.
        if not _in_scope(intent["target"], scope):
            jobs.add_step(session, job, role="worker", name=intent["tool"],
                          state="blocked", detail={"reason": "out of scope at run time"})
            _audit(session, plan.assessment_id, f"job:{job.id}",
                   f"trinity_{intent['tool']}", "deny",
                   {"job_id": job.id, "intent": intent["id"], "reason": "out of scope"})
            results.append({"intent": intent["id"], "tool": intent["tool"], "state": "blocked"})
            continue

        detail: dict = {"intent": intent["id"], "tool": intent["tool"],
                        "target": intent["target"], "why": intent["why"]}
        try:
            if intent["tool"] == "discovery":
                detail.update(_run_discovery_tool(session, a, auth, scope, intent, job))
            elif intent["tool"] == "evidence_review":
                review = _run_review_tool(session, a, intent)
                confirmed += review["confirmed"]
                rejected += review["rejected"]
                detail.update(review)
            else:
                detail = {**detail, "error": "unknown tool"}
                jobs.add_step(session, job, role="worker", name=intent["tool"],
                              state="failed", detail=detail)
                continue
            detail["state"] = "ok"
        except Exception as exc:  # noqa: BLE001 — one failed intent does not erase the trace
            detail["state"] = "failed"
            detail["error"] = str(exc)[:500]
        tokens_prompt = tokens_completion = 0
        cost = 0.0
        if router is not None and detail.get("state") == "ok":
            session.commit()
            routed = router.route("coder",
                                  "Summarise this completed step in one line: " +
                                  f"{intent['tool']} on {intent['target']}",
                                  assessment_id=a.id, max_tokens=120)
            detail["worker_summary"] = routed.response.text.strip()[:400]
            tokens_prompt = routed.response.prompt_tokens
            tokens_completion = routed.response.completion_tokens
            cost = routed.cost_usd
        jobs.add_step(session, job, role="worker", name=intent["tool"],
                      state="ok" if detail["state"] == "ok" else "failed",
                      detail=detail, prompt_tokens=tokens_prompt,
                      completion_tokens=tokens_completion, cost_usd=cost)
        _audit(session, a.id, f"job:{job.id}", f"trinity_{intent['tool']}", "allow",
               {"job_id": job.id, "intent": intent["id"], "state": detail["state"],
                "cost_usd": cost})
        results.append({"intent": intent["id"], "tool": intent["tool"],
                        "state": detail["state"]})
        session.commit()

    verification = _verify(session, a, job, cancelled)
    jobs.add_step(session, job, role="verifier", name="verify", detail=verification)
    _audit(session, a.id, f"job:{job.id}", "trinity_verification", "allow",
           {"job_id": job.id, **verification})
    job.result = {"plan_id": plan.id, "intents": results,
                  "verification": verification, "approved_by": approved_by}
    plan.status = "approved"
    session.commit()
    progress(95, "verification finished")


# ------------------------------------------------------------------- tools ---

def _run_discovery_tool(session: Session, a: Assessment, auth, scope, intent: dict,
                        job: Job) -> dict:
    from ..engines.discovery.engine import DiscoveryParams, PublicSurfaceDiscoveryEngine

    if auth is None:
        raise RuntimeError("assessment is not authorized")
    params = DiscoveryParams(subdomains=[], ports=[80, 443], api_doc_paths=[],
                             sensitive_paths=[], max_requests=20)
    engine_job = PublicSurfaceDiscoveryEngine(_probe_backend()).run_job(
        session, assessment_id=a.id, auth=auth, scope=scope, params=params,
        run_id=job.id)
    return {"engine_job": engine_job.id, "stats": engine_job.stats}


def _run_review_tool(session: Session, a: Assessment, intent: dict) -> dict:
    findings = session.execute(
        select(Finding).where(Finding.assessment_id == a.id)).scalars().all()
    confirmed = rejected = 0
    for f in findings:
        if f.verification_status == "confirmed":
            continue
        has_evidence = len(f.evidence) > 0
        f.verification_status = "confirmed" if has_evidence else "rejected"
        f.verified_by = "trinity:verifier"
        f.verified_at = dt.datetime.now(dt.timezone.utc)
        reason = ("Confirmed: stored evidence supports the finding."
                  if has_evidence else "Rejected: no stored evidence supports the finding.")
        session.add(AuditEvent(
            assessment_id=a.id, actor="trinity:verifier",
            action=f"verification_{f.verification_status}", decision="allow",
            detail={"finding_id": f.id, "reason": reason, "tool": "evidence_review"}))
        confirmed += 1 if has_evidence else 0
        rejected += 0 if has_evidence else 1
    return {"confirmed": confirmed, "rejected": rejected,
            "reason": "Verification needs stored evidence; a finding without evidence is rejected."}


def _verify(session: Session, a: Assessment, job: Job, cancelled) -> dict:
    """Final verification pass. Never confirms without evidence."""
    if _checkpoint(cancelled):
        return {"state": "skipped", "reason": "cancelled"}
    findings = session.execute(
        select(Finding).where(Finding.assessment_id == a.id)).scalars().all()
    supported = 0
    unsupported = 0
    for f in findings:
        if f.verification_status == "unverified":
            if f.evidence:
                f.verification_status = "confirmed"
                f.verified_by = "trinity:verifier"
                f.verified_at = dt.datetime.now(dt.timezone.utc)
                reason = "Confirmed: evidence is attached to the finding."
                supported += 1
            else:
                f.verification_status = "rejected"
                f.verified_by = "trinity:verifier"
                f.verified_at = dt.datetime.now(dt.timezone.utc)
                reason = "Rejected: no evidence is attached to the finding."
                unsupported += 1
            session.add(AuditEvent(
                assessment_id=a.id, actor="trinity:verifier",
                action=f"verification_{f.verification_status}", decision="allow",
                detail={"finding_id": f.id, "reason": reason, "job_id": job.id}))
    session.commit()
    return {"confirmed_with_evidence": supported, "rejected_without_evidence": unsupported}
