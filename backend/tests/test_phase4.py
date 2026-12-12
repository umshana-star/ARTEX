"""Phase 4 — verification, retests, stored reports, settings and usage."""
from __future__ import annotations

import uuid

import pytest

from artex.db import SessionLocal
from artex.models import Assessment, Asset, Confidence, Finding, Severity, Target


@pytest.fixture
def seeded(operator_client):
    s = SessionLocal()
    try:
        a = Assessment(name=f"p4-{uuid.uuid4().hex[:6]}")
        a.targets.append(Target(kind="domain", value=f"p4-{uuid.uuid4().hex[:4]}.example.test"))
        s.add(a)
        s.flush()
        asset = Asset(assessment_id=a.id, scope_ref=a.targets[0].value, kind="host",
                      value=f"p4-{uuid.uuid4().hex[:4]}.example.test",
                      confidence=Confidence.discovered)
        s.add(asset)
        s.flush()
        f = Finding(assessment_id=a.id, asset_id=asset.id, engine="access_control",
                    title="p4 finding", severity=Severity.high, confidence=Confidence.exposed,
                    scope_ref=a.targets[0].value, description="body",
                    remediation="fix it")
        s.add(f)
        s.commit()
        return {"assessment_id": a.id, "finding_id": f.id, "target": a.targets[0].value}
    finally:
        s.close()


# ---- verification -----------------------------------------------------------

def test_finding_starts_unverified(operator_client, seeded):
    body = operator_client.get(f"/api/findings/{seeded['finding_id']}").json()
    assert body["verification_status"] == "unverified"
    assert body["verified"] is False
    assert body["verified_by"] == "" and body["verified_at"] is None
    assert body["retests"] == []


def test_operator_confirms_and_rejects(operator_client, seeded):
    fid = seeded["finding_id"]
    r = operator_client.post(f"/api/findings/{fid}/verification",
                             json={"status": "confirmed", "note": "reproduced"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verification_status"] == "confirmed"
    assert body["verified_by"].startswith("operator:")
    assert body["verified_at"]

    detail = operator_client.get(f"/api/findings/{fid}").json()
    assert detail["verified"] is True
    assert detail["verification_status"] == "confirmed"

    r = operator_client.post(f"/api/findings/{fid}/verification",
                             json={"status": "rejected"})
    assert r.status_code == 200
    detail = operator_client.get(f"/api/findings/{fid}").json()
    assert detail["verification_status"] == "rejected" and detail["verified"] is False

    r = operator_client.post(f"/api/findings/{fid}/verification",
                             json={"status": "unverified"})
    detail = operator_client.get(f"/api/findings/{fid}").json()
    assert detail["verification_status"] == "unverified"
    assert detail["verified_by"] == "" and detail["verified_at"] is None


def test_verification_requires_operator(client, reviewer_client, seeded):
    aid = seeded["finding_id"]
    assert client.post(f"/api/findings/{aid}/verification",
                       json={"status": "confirmed"}).status_code == 401
    assert reviewer_client.post(f"/api/findings/{aid}/verification",
                                json={"status": "confirmed"}).status_code == 403


def test_verification_validates_input(operator_client, seeded):
    fid = seeded["finding_id"]
    r = operator_client.post(f"/api/findings/{fid}/verification", json={"status": "maybe"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    r = operator_client.post(f"/api/findings/{fid}/verification",
                             json={"status": "confirmed", "extra": 1})
    assert r.status_code == 422
    r = operator_client.post(f"/api/findings/{uuid.uuid4().hex}/verification",
                             json={"status": "confirmed"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_overview_counts_confirmed_only(operator_client, seeded):
    fid = seeded["finding_id"]
    before = operator_client.get("/api/overview").json()
    operator_client.post(f"/api/findings/{fid}/verification", json={"status": "confirmed"})
    after = operator_client.get("/api/overview").json()
    assert after["findings_verified"] == before["findings_verified"] + 1
    assert after["findings_unverified"] == before["findings_unverified"] - 1


# ---- retests ----------------------------------------------------------------

def test_request_retest_creates_pending_attempt(operator_client, seeded):
    fid = seeded["finding_id"]
    r = operator_client.post(f"/api/findings/{fid}/retests", json={"note": "after the fix"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["result"] == "pending" and body["requested_by"].startswith("operator:")
    assert body["note"] == "after the fix" and body["requested_at"]

    detail = operator_client.get(f"/api/findings/{fid}").json()
    assert len(detail["retests"]) == 1
    assert detail["retests"][0]["id"] == body["id"]
    assert detail["retests"][0]["result"] == "pending"


def test_retest_requires_operator(client, reviewer_client, seeded):
    fid = seeded["finding_id"]
    assert client.post(f"/api/findings/{fid}/retests", json={}).status_code == 401
    assert reviewer_client.post(f"/api/findings/{fid}/retests", json={}).status_code == 403


# ---- settings ---------------------------------------------------------------

def test_settings_defaults_and_shape(operator_client):
    body = operator_client.get("/api/settings").json()
    assert set(body) >= {"ai_providers", "workers", "budgets", "approval_policy",
                        "scope_rules", "noise_profile", "secrets"}
    assert isinstance(body["ai_providers"], list)
    assert body["workers"]["concurrency"] >= 1
    assert body["budgets"]["monthly_usd"] >= 0
    assert body["secrets"] == [] or all("hint" in s and "ciphertext" not in s for s in body["secrets"])


def test_settings_update_persists_and_validates(operator_client):
    r = operator_client.put("/api/settings", json={
        "workers": {"concurrency": 4},
        "noise_profile": {"level": "medium", "rate_limit_per_second": 1.5, "timeout_seconds": 15},
    })
    assert r.status_code == 200, r.text
    body = operator_client.get("/api/settings").json()
    assert body["workers"]["concurrency"] == 4
    assert body["noise_profile"]["level"] == "medium"

    bad = operator_client.put("/api/settings", json={"workers": {"concurrency": 99}})
    assert bad.status_code == 422
    payload = bad.json()
    assert payload["error"]["code"] == "validation_error"
    assert "workers.concurrency" in payload["fields"]

    bad2 = operator_client.put("/api/settings", json={
        "scope_rules": {"default_intensity": "safe", "deny_private_ranges": True,
                        "allowed_ports": [0], "max_targets": 5}})
    assert bad2.status_code == 422
    assert "scope_rules.allowed_ports" in bad2.json()["fields"]

    bad3 = operator_client.put("/api/settings", json={
        "ai_providers": [{"name": "x", "provider": "modal", "model": "m"}]})
    assert bad3.status_code == 422
    assert "ai_providers.0.base_url" in bad3.json()["fields"]


def test_secret_is_write_only_and_masked(operator_client):
    value = "sk-test-abcdefghijklmnop-4321"
    r = operator_client.put("/api/settings", json={"secrets": {"anthropic_api_key": value}})
    assert r.status_code == 200, r.text
    assert value not in r.text

    body = operator_client.get("/api/settings").json()
    entry = next(s for s in body["secrets"] if s["name"] == "anthropic_api_key")
    assert entry["set"] is True and entry["hint"] == "…4321"
    assert value not in str(body)

    # Stored encrypted, and decrypts back to the same value.
    from artex.models import SecretSetting
    from artex.security.secrets import decrypt_secret
    s = SessionLocal()
    try:
        row = s.get(SecretSetting, "anthropic_api_key")
        assert row is not None and value not in row.ciphertext
        assert decrypt_secret(row.ciphertext) == value
    finally:
        s.close()


def test_settings_roles(client, reviewer_client, operator_client):
    assert client.get("/api/settings").status_code == 401
    assert reviewer_client.get("/api/settings").status_code == 200
    assert reviewer_client.put("/api/settings", json={"workers": {"concurrency": 3}}).status_code == 403
    assert operator_client.put("/api/settings", json={"workers": {"concurrency": 3}}).status_code == 200


# ---- usage ------------------------------------------------------------------

def test_usage_reflects_model_call_rows(operator_client):
    before = operator_client.get("/api/usage").json()
    r = operator_client.post("/ai/compare", json={"hypothesis": "IDOR", "evidence": []})
    assert r.status_code == 200
    after = operator_client.get("/api/usage").json()

    assert after["month_totals"]["calls"] == before["month_totals"]["calls"] + 4
    assert after["all_time_totals"]["calls"] >= 4
    assert after["month_totals"]["prompt_tokens"] > 0
    assert after["month_totals"]["completion_tokens"] > 0
    assert after["month_totals"]["cost_usd"] == 0.0  # offline provider is free
    assert {m["role"] for m in after["by_role"]} >= {"lead", "research", "coder", "reviewer"}
    assert after["budget"]["spent_month_usd"] == after["month_totals"]["cost_usd"]
    assert after["budget"]["remaining_usd"] >= 0


def test_usage_requires_session(client):
    assert client.get("/api/usage").status_code == 401


# ---- reports ----------------------------------------------------------------

def test_generate_report_requires_operator(client, reviewer_client, seeded):
    payload = {"assessment_id": seeded["assessment_id"], "type": "access_control"}
    assert client.post("/api/reports/generate", json=payload).status_code == 401
    assert reviewer_client.post("/api/reports/generate", json=payload).status_code == 403
    assert reviewer_client.get("/api/reports").status_code == 200
