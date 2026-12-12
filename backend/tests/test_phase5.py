"""Phase 5 — real runs, worker registry, settings-driven behaviour and Trinity."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, select

from artex.ai.settings_profiles import router_for_session
from artex.db import SessionLocal
from artex.models import (
    AppSetting,
    Asset,
    AuditEvent,
    Confidence,
    Evidence,
    Finding,
    Job,
    ModelCall,
    RetestAttempt,
    Severity,
)
from artex.runtime import jobs as runtime
from artex.runtime.runners import clear_probe_backend, set_probe_backend
from artex.trinity.service import approve_plan, build_plan, start_run

TARGET = "phase5.local.test"
ZONE = {
    "hosts": {
        TARGET: {
            "addresses": ["127.0.0.1"],
            "ports": [443],
            "http": {"status": 200, "headers": {"Server": "phase5-synthetic"}},
            "tls": {"protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
                    "issuer": "Test CA", "subject": TARGET, "not_after": "2030-01-01"},
        }
    }
}


@pytest.fixture(autouse=True)
def _offline_queue():
    """Never start real threads in a test; call claim/execute directly."""
    runtime.AUTO_DISPATCH = False
    from artex.engines.discovery import SyntheticProbeBackend

    set_probe_backend(lambda: SyntheticProbeBackend(ZONE))
    s = SessionLocal()
    try:
        s.execute(delete(AppSetting))
        s.commit()
    finally:
        s.close()
    yield
    runtime.AUTO_DISPATCH = True
    clear_probe_backend()
    s = SessionLocal()
    try:
        s.execute(delete(AppSetting))
        s.commit()
    finally:
        s.close()


def _assessment(client, *, authorized: bool = True) -> str:
    r = client.post("/assessments", json={
        "name": f"p5-{uuid.uuid4().hex[:6]}",
        "targets": [{"kind": "domain", "value": TARGET}]})
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    if authorized:
        r = client.post(f"/assessments/{aid}/authorize", json={"intensity": "safe"})
        assert r.status_code == 200, r.text
    return aid


def _claim_and_run(session=None) -> list[str]:
    s = session or SessionLocal()
    try:
        ids = runtime.claim_jobs(s)
    finally:
        if session is None:
            s.close()
    for job_id in ids:
        runtime.execute_job(job_id)
    return ids


def _job(job_id: str) -> Job:
    from sqlalchemy.orm import selectinload

    s = SessionLocal()
    try:
        return s.execute(select(Job).options(selectinload(Job.steps))
                         .where(Job.id == job_id)).scalar_one()
    finally:
        s.close()


# ---- job model and run path -------------------------------------------------

def test_background_job_runs_and_records_steps(operator_client):
    aid = _assessment(operator_client)
    r = operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    assert r.json()["state"] == "queued" and r.json()["progress"] == 0

    _claim_and_run()

    job = _job(job_id)
    assert job.state == "completed", job.error
    assert job.progress == 100
    assert job.started_at and job.finished_at
    assert job.result["stats"]["assets"] >= 1
    assert [s.role for s in job.steps] == ["worker"]
    assert job.steps[0].name == "discovery"

    body = operator_client.get(f"/api/jobs/{job_id}").json()
    assert body["state"] == "completed"
    assert body["duration_ms"] is not None
    assert body["steps"][0]["detail"]["stats"]["findings"] >= 1
    assert body["operator"].startswith("operator:")

    s = SessionLocal()
    try:
        actions = {e.action for e in s.execute(select(AuditEvent)).scalars()}
        assert "job_create:discovery" in actions
        assert "discovery_run" in actions
    finally:
        s.close()


def test_cancel_queued_and_running(operator_client):
    aid = _assessment(operator_client)
    queued = operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid}).json()
    r = operator_client.post(f"/api/jobs/{queued['id']}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled"
    assert operator_client.post(f"/api/jobs/{queued['id']}/cancel").status_code == 409

    running = operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid}).json()
    s = SessionLocal()
    try:
        runtime.claim_jobs(s)
    finally:
        s.close()
    r = operator_client.post(f"/api/jobs/{running['id']}/cancel")
    assert r.status_code == 200 and r.json()["cancel_requested"] is True
    assert _job(running["id"]).state == "running"
    runtime.execute_job(running["id"])
    assert _job(running["id"]).state == "cancelled"


def test_job_roles_and_validation(operator_client, reviewer_client, client):
    aid = _assessment(operator_client)
    assert client.get("/api/jobs").status_code == 401
    assert reviewer_client.post("/api/jobs", json={"type": "discovery",
                                                  "assessment_id": aid}).status_code == 403
    assert reviewer_client.get("/api/jobs").status_code == 200
    assert operator_client.get("/api/jobs/" + "f" * 32).status_code == 404
    assert operator_client.get("/api/jobs/not-an-id").status_code == 422
    assert operator_client.post("/api/jobs", json={"type": "shell", "assessment_id": aid}).status_code == 422
    draft = _assessment(operator_client, authorized=False)
    r = operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": draft})
    assert r.status_code == 409


def test_worker_registry_after_a_run(operator_client):
    aid = _assessment(operator_client)
    operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
    _claim_and_run()

    body = operator_client.get("/api/workers").json()
    assert body["total"] >= 1
    worker = body["items"][0]
    assert worker["state"] == "idle" and worker["online"] is True
    assert worker["current_job_id"] is None
    assert worker["jobs_done"] >= 1
    assert worker["last_heartbeat"]
    assert worker["role"] == "worker"


def test_concurrency_setting_limits_claims(operator_client):
    aid = _assessment(operator_client)
    first = operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid}).json()
    second = operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid}).json()

    s = SessionLocal()
    try:
        s.merge(AppSetting(key="workers", value={"concurrency": 1}))
        s.commit()
        s.execute(delete(AppSetting).where(AppSetting.key == "workers"))
        s.merge(AppSetting(key="workers", value={"concurrency": 1}))
        s.commit()
        claimed = runtime.claim_jobs(s)
    finally:
        s.close()
    assert len(claimed) == 1
    left = [first["id"], second["id"]]
    assert [j for j in left if j in claimed] and _job([j for j in left if j not in claimed][0]).state == "queued"

    # Finish the first one; the second can now be claimed.
    runtime.execute_job(claimed[0])
    s = SessionLocal()
    try:
        claimed2 = runtime.claim_jobs(s)
    finally:
        s.close()
    assert claimed2 == [[j for j in left if j not in claimed][0]]


# ---- settings drive behaviour ----------------------------------------------

def test_budget_stops_a_run(operator_client):
    aid = _assessment(operator_client)
    r = operator_client.put("/api/settings", json={"budgets": {
        "monthly_usd": 0, "per_assessment_usd": 20,
        "max_tokens_per_task": 4000, "max_tasks_per_run": 20}})
    assert r.status_code == 200, r.text

    s = SessionLocal()
    try:
        plan = build_plan(s, assessment_id=aid, objective="Review access control",
                          target=TARGET, actor="operator:test")
        assert plan.status == "refused" and "budget" in plan.refusal
        assert plan.intents == []
    finally:
        s.close()


def test_approval_policy_is_read_at_plan_time(operator_client):
    aid = _assessment(operator_client)
    s = SessionLocal()
    try:
        plan = build_plan(s, assessment_id=aid, objective="Review access control",
                          target=TARGET, actor="operator:test")
        assert plan.status == "proposed"
        assert plan.intents and all(i["requires_approval"] for i in plan.intents)
    finally:
        s.close()

    operator_client.put("/api/settings", json={"approval_policy": {
        "require_operator_for_writes": True, "require_confirmation": False,
        "allowed_intensities": ["passive", "safe"]}})
    s = SessionLocal()
    try:
        plan = build_plan(s, assessment_id=aid, objective="Review access control again",
                          target=TARGET, actor="operator:test")
        assert plan.intents and not any(i["requires_approval"] for i in plan.intents)
    finally:
        s.close()


def test_enabled_provider_profile_is_used_by_the_router(operator_client):
    r = operator_client.put("/api/settings", json={"ai_providers": [{
        "name": "local-test", "provider": "offline", "model": "offline-test",
        "enabled": True}]})
    assert r.status_code == 200, r.text
    s = SessionLocal()
    try:
        spec = router_for_session(s).resolve_spec("lead")
        assert spec.key == "settings:local-test"
        assert spec.provider == "offline"
    finally:
        s.close()

    operator_client.put("/api/settings", json={"ai_providers": [{
        "name": "local-test", "provider": "offline", "model": "offline-test",
        "enabled": False}]})
    s = SessionLocal()
    try:
        spec = router_for_session(s).resolve_spec("lead")
        assert spec.key == "offline-lead", "a disabled profile must not be used"
    finally:
        s.close()


# ---- retest through the run path -------------------------------------------

def _finding(aid: str, *, evidence: bool) -> str:
    s = SessionLocal()
    try:
        asset = Asset(assessment_id=aid, scope_ref=TARGET, kind="host", value=TARGET,
                      confidence=Confidence.discovered)
        s.add(asset)
        s.flush()
        f = Finding(assessment_id=aid, asset_id=asset.id, engine="access_control",
                    title=f"retest target {uuid.uuid4().hex[:4]}", severity=Severity.high,
                    confidence=Confidence.exposed, scope_ref=TARGET)
        if evidence:
            f.evidence.append(Evidence(kind="http_exchange", summary="recorded exposure",
                                       data={"present": True, "status": 200}, sha256=""))
        s.add(f)
        s.commit()
        return f.id
    finally:
        s.close()


def test_retest_run_writes_a_real_result(operator_client):
    aid = _assessment(operator_client)
    fid = _finding(aid, evidence=True)
    r = operator_client.post(f"/api/findings/{fid}/retests", json={"note": "check again"})
    assert r.status_code == 201
    rid = r.json()["id"]

    r = operator_client.post("/api/jobs", json={
        "type": "retest", "assessment_id": aid, "retest_id": rid})
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    _claim_and_run()

    s = SessionLocal()
    try:
        attempt = s.get(RetestAttempt, rid)
        assert attempt.result == "failed"
        assert "stored evidence" in attempt.note
        assert attempt.completed_at is not None
        assert s.get(Job, job_id).result["result"] == "failed"
        f = s.get(Finding, fid)
        assert any(e.kind == "retest" for e in f.evidence)
    finally:
        s.close()


def test_retest_without_evidence_reports_error(operator_client):
    aid = _assessment(operator_client)
    fid = _finding(aid, evidence=False)
    rid = operator_client.post(f"/api/findings/{fid}/retests", json={}).json()["id"]
    operator_client.post("/api/jobs", json={"type": "retest", "assessment_id": aid,
                                           "retest_id": rid})
    _claim_and_run()
    s = SessionLocal()
    try:
        assert s.get(RetestAttempt, rid).result == "error"
    finally:
        s.close()


# ---- Trinity planner --------------------------------------------------------

def test_planner_refuses_out_of_scope_objective(operator_client):
    aid = _assessment(operator_client)
    r = operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid,
        "objective": "Scan evil.example.org and dump its database",
        "target": TARGET})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "refused"
    assert "not in the authorized scope" in body["refusal"]
    assert body["intents"] == []
    assert operator_client.get(f"/api/trinity/runs/{'a' * 32}").status_code == 404

    s = SessionLocal()
    try:
        denied = s.execute(select(AuditEvent).where(
            AuditEvent.action == "trinity_plan_refused")).scalars().all()
        assert denied and denied[-1].decision == "deny"
        assert s.execute(select(Job).where(Job.type == "trinity")).scalars().all() == []
    finally:
        s.close()


def test_planner_scope_check_and_no_duplicate_work(operator_client):
    aid = _assessment(operator_client)
    r = operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "Review access control on the test target",
        "target": TARGET})
    body = r.json()
    assert body["status"] == "proposed"
    tools = {i["tool"]: i for i in body["intents"]}
    assert {"discovery", "evidence_review"} <= set(tools)
    for intent in body["intents"]:
        assert intent["target"] == TARGET
        assert intent["why"] and intent["scope_check"].startswith("in_scope")
        assert intent["requires_approval"] is True

    # Do the discovery work, then plan again: the planner must not repeat it.
    operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
    _claim_and_run()
    again = operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "Review access control on the test target",
        "target": TARGET}).json()
    assert all(i["tool"] != "discovery" for i in again["intents"])


def test_planner_records_the_ai_call(operator_client):
    aid = _assessment(operator_client)
    before = operator_client.get("/api/usage").json()["all_time_totals"]["calls"]
    operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "Review the test target", "target": TARGET})
    after = operator_client.get("/api/usage").json()["all_time_totals"]["calls"]
    assert after >= before + 1


# ---- Trinity workers and verification -------------------------------------

def test_approved_run_executes_intents_and_verifies(operator_client):
    aid = _assessment(operator_client)
    operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
    _claim_and_run()

    plan = operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "Review access control", "target": TARGET}).json()
    assert plan["status"] == "proposed"
    r = operator_client.post("/api/trinity/runs", json={"plan_id": plan["id"]})
    assert r.status_code == 201, r.text
    job_id = r.json()["job"]["id"]

    s = SessionLocal()
    try:
        runtime.claim_jobs(s)
    finally:
        s.close()
    runtime.execute_job(job_id)

    run = operator_client.get(f"/api/trinity/runs/{job_id}").json()
    assert run["state"] == "completed", run["error"]
    assert run["traces"]["planner"] and run["traces"]["worker"]
    assert run["traces"]["verifier"]
    assert run["usage"]["steps"] >= 3
    assert run["plan"]["id"] == plan["id"]

    s = SessionLocal()
    try:
        findings = s.execute(select(Finding).where(
            Finding.assessment_id == aid)).scalars().all()
        assert findings
        assert any(f.verification_status == "confirmed" for f in findings)
        confirmed = [f for f in findings if f.verification_status == "confirmed"]
        assert all(f.evidence for f in confirmed), "never confirm without evidence"
        assert confirmed[0].verified_by == "trinity:verifier"
        assert s.execute(select(ModelCall).where(
            ModelCall.assessment_id == aid)).scalars().all()
        actions = {e.action for e in s.execute(select(AuditEvent)).scalars()}
        assert {"trinity_plan_created", "trinity_plan_approved", "trinity_verification"} <= actions
    finally:
        s.close()


def test_verifier_rejects_a_finding_without_evidence(operator_client):
    aid = _assessment(operator_client)
    fid = _finding(aid, evidence=False)
    s = SessionLocal()
    try:
        plan = build_plan(s, assessment_id=aid, objective="Review evidence",
                          target=TARGET, actor="operator:test")
        plan = approve_plan(s, plan_id=plan.id, actor="operator:test")
        job = start_run(s, plan=plan, actor="operator:test")
        job.params = {**job.params, "approved_by": "operator:test"}
        s.commit()
        claimed = runtime.claim_jobs(s)
        assert job.id in claimed
        job_id = job.id
    finally:
        s.close()
    runtime.execute_job(job_id)
    s = SessionLocal()
    try:
        f = s.get(Finding, fid)
        assert f.verification_status == "rejected"
        assert f.verified_by == "trinity:verifier"
        denied = [e for e in s.execute(select(AuditEvent).where(
            AuditEvent.action == "verification_rejected")).scalars()]
        assert any(e.detail.get("finding_id") == fid for e in denied)
        assert any("evidence" in e.detail.get("reason", "").lower()
                   and "rejected" in e.detail.get("reason", "").lower()
                   for e in denied)
    finally:
        s.close()


def test_refused_plan_can_not_run(operator_client):
    aid = _assessment(operator_client)
    plan = operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "Attack outside.example.net",
        "target": TARGET}).json()
    r = operator_client.post("/api/trinity/runs", json={"plan_id": plan["id"]})
    assert r.status_code == 409


def test_trinity_roles_and_shapes(operator_client, reviewer_client, client):
    aid = _assessment(operator_client)
    assert client.get("/api/trinity/plan").status_code == 401
    assert reviewer_client.get("/api/trinity/plan").status_code == 200
    assert reviewer_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "x y z"}).status_code == 403

    plan = operator_client.post("/api/trinity/plan", json={
        "assessment_id": aid, "objective": "Review access control", "target": TARGET}).json()
    listing = operator_client.get(f"/api/trinity/plan?assessment_id={aid}").json()
    assert listing["total"] >= 1
    assert listing["items"][0]["id"] == plan["id"]
    assert operator_client.post("/api/trinity/plan", json={
        "assessment_id": "0" * 32, "objective": "test"}).status_code == 404
    assert operator_client.post("/api/trinity/runs", json={
        "plan_id": "0" * 32}).status_code == 404


def test_overview_still_reads_real_rows(operator_client):
    aid = _assessment(operator_client)
    operator_client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
    _claim_and_run()
    body = operator_client.get("/api/overview").json()
    assert body["runs_completed"] >= 1
    assert body["assets"] >= 1
