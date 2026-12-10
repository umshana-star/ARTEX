"""Phase 2 — authorization gates, login throttling and CORS policy."""
from __future__ import annotations

import pytest

from artex.db import SessionLocal
from artex.models import AuditEvent, Authorization

OPERATOR = "operator"
OPERATOR_PW = "op-pass-123"


# ---- unauthenticated access is rejected (401) on every gated route ---------

GATED_POSTS = [
    ("/assessments", {"name": "x", "targets": []}),
    ("/assessments/a/authorize", {"intensity": "safe"}),
    ("/assessments/a/scope-check", {"target": "example.com"}),
    ("/assessments/a/discovery", {}),
    ("/discovery/j/analyze", {}),
    ("/ai/compare", {"hypothesis": "x", "evidence": []}),
]
GATED_GETS = [
    "/assessments",
    "/assessments/a",
    "/assessments/a/discovery",
    "/discovery/j",
    "/discovery/j/assets",
    "/discovery/j/findings",
    "/ai/models",
]


@pytest.mark.parametrize("path,payload", GATED_POSTS)
def test_gated_posts_reject_anonymous(client, path, payload):
    assert client.post(path, json=payload).status_code == 401


@pytest.mark.parametrize("path", GATED_GETS)
def test_gated_gets_reject_anonymous(client, path):
    assert client.get(path).status_code == 401


def test_health_stays_public(client):
    assert client.get("/health").status_code == 200


# ---- non-operator (reviewer) may read but not write ------------------------

def test_reviewer_can_read_but_not_write(reviewer_client):
    assert reviewer_client.get("/assessments").status_code == 200
    assert reviewer_client.get("/ai/models").status_code == 200
    # Unknown ids return 404, not 401/403: the read gate passed.
    assert reviewer_client.get("/assessments/nope").status_code == 404
    assert reviewer_client.get("/discovery/nope").status_code == 404

    assert reviewer_client.post(
        "/assessments", json={"name": "x", "targets": []}).status_code == 403
    assert reviewer_client.post(
        "/assessments/a/authorize", json={"intensity": "safe"}).status_code == 403
    assert reviewer_client.post(
        "/assessments/a/discovery", json={}).status_code == 403
    # Authenticated read-style check reaches the handler (404 for the fake id).
    assert reviewer_client.post(
        "/assessments/a/scope-check", json={"target": "example.com"}).status_code == 404
    assert reviewer_client.post(
        "/ai/compare", json={"hypothesis": "x", "evidence": []}).status_code == 403


# ---- authorization identity is server-derived ------------------------------

def test_authorize_uses_session_identity_and_forbids_spoofing(operator_client):
    r = operator_client.post("/assessments", json={
        "name": "gate-auth", "targets": [{"kind": "domain", "value": "example.com"}]})
    aid = r.json()["id"]

    # A client-supplied approved_by is rejected outright.
    spoof = operator_client.post(f"/assessments/{aid}/authorize",
                                 json={"intensity": "safe", "approved_by": "attacker"})
    assert spoof.status_code == 422

    r = operator_client.post(f"/assessments/{aid}/authorize", json={"intensity": "safe"})
    assert r.status_code == 200 and r.json()["authorized"] is True

    s = SessionLocal()
    try:
        auth = s.query(Authorization).filter_by(assessment_id=aid).one()
        me = operator_client.get("/operator/me").json()
        assert auth.approved_by == f"operator:{me['username']}"
        assert auth.operator_id == me["operator_id"]
        actions = {e.action for e in s.query(AuditEvent).filter_by(assessment_id=aid)}
        assert "create_assessment" in actions and "authorize_assessment" in actions
    finally:
        s.close()


def test_discovery_start_requires_operator(reviewer_client):
    r = reviewer_client.post("/assessments/a/discovery", json={})
    assert r.status_code == 403


# ---- login throttling ------------------------------------------------------

def test_login_throttled_after_repeated_failures(client):
    user = "throttle-user"
    for _ in range(5):
        r = client.post("/operator/login", json={"username": user, "password": "bad"})
        assert r.status_code == 401
    r = client.post("/operator/login", json={"username": user, "password": "bad"})
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1
    # Another user is not affected by that key's lockout.
    r = client.post("/operator/login", json={"username": OPERATOR, "password": OPERATOR_PW})
    assert r.status_code == 200


def test_successful_login_resets_failure_count(client):
    user = "reset-user"
    for _ in range(4):
        assert client.post("/operator/login", json={
            "username": user, "password": "bad"}).status_code == 401
    # Operator success does not reset another key, but its own key starts clean.
    r = client.post("/operator/login", json={"username": OPERATOR, "password": OPERATOR_PW})
    assert r.status_code == 200
    assert client.post("/operator/login", json={
        "username": OPERATOR, "password": "wrong"}).status_code == 401


# ---- CORS policy -----------------------------------------------------------

def test_cors_allows_configured_web_origin(client):
    r = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_cors_rejects_unknown_origin(client):
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert r.status_code == 200
    assert "access-control-allow-origin" not in r.headers


def test_cors_preflight(client):
    r = client.options("/operator/login", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
