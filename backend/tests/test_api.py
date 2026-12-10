"""End-to-end API tests via FastAPI TestClient (offline, SQLite).

Assessment create/authorize, discovery start and AI compare are operator-only.
Read endpoints accept any authenticated account (reviewer role).
"""
from __future__ import annotations


def test_health_public(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_assessment_routes_require_authentication(client):
    assert client.post("/assessments", json={"name": "x", "targets": []}).status_code == 401
    assert client.get("/assessments").status_code == 401
    assert client.get("/assessments/does-not-exist").status_code == 401
    assert client.post("/assessments/x/authorize", json={"intensity": "safe"}).status_code == 401
    assert client.post("/assessments/x/scope-check", json={"target": "example.com"}).status_code == 401


def test_assessment_lifecycle_and_scope_gate(operator_client):
    client = operator_client
    # Create with scope.
    r = client.post(
        "/assessments",
        json={"name": "acme test", "targets": [{"kind": "domain", "value": "example.com"}]},
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    assert r.json()["authorized"] is False

    # Before authorization: in-scope target is still denied (no auth record).
    r = client.post(f"/assessments/{aid}/scope-check", json={"target": "api.example.com"})
    assert r.status_code == 200 and r.json()["allowed"] is False

    # Authorize (identity is server-derived).
    r = client.post(f"/assessments/{aid}/authorize", json={"intensity": "safe"})
    assert r.status_code == 200 and r.json()["authorized"] is True

    # In-scope now allowed.
    r = client.post(f"/assessments/{aid}/scope-check", json={"target": "api.example.com"})
    assert r.json()["allowed"] is True

    # Out-of-scope denied.
    r = client.post(f"/assessments/{aid}/scope-check", json={"target": "evil.com"})
    assert r.json()["allowed"] is False

    # Intensity escalation denied.
    r = client.post(
        f"/assessments/{aid}/scope-check",
        json={"target": "example.com", "intensity": "validated"},
    )
    assert r.json()["allowed"] is False


def test_cannot_authorize_empty_scope(operator_client):
    client = operator_client
    r = client.post("/assessments", json={"name": "no scope", "targets": []})
    aid = r.json()["id"]
    r = client.post(f"/assessments/{aid}/authorize", json={"intensity": "safe"})
    assert r.status_code == 400


def test_ai_models_status_requires_session(client, operator_client, reviewer_client):
    assert client.get("/ai/models").status_code == 401
    assert reviewer_client.get("/ai/models").status_code == 200
    r = operator_client.get("/ai/models")
    assert r.status_code == 200
    body = r.json()
    assert body["ai_mode"] == "offline"
    assert set(body["roles"]) == {"lead", "research", "coder", "reviewer"}
    assert "no abliterated" in body["roles"]["research"]["policy"]


def test_ai_compare_requires_operator(operator_client, reviewer_client):
    payload = {"hypothesis": "IDOR on /orders/{id}", "evidence": []}
    assert reviewer_client.post("/ai/compare", json=payload).status_code == 403
    r = operator_client.post("/ai/compare", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "needs_evidence"
    assert "not proof" in body["note"].lower()
