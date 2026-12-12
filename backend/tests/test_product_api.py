"""Phase 3 — product read API: shapes, role access, filters and errors.

The DB is shared across the test session, so every test scopes its assertions
with a unique search term or its own assessment id.
"""
from __future__ import annotations

import datetime as dt
import uuid

import pytest

from artex.db import SessionLocal
from artex.models import Asset, Confidence, Finding, Severity

ROUTES = [
    "/api/overview",
    "/api/targets",
    "/api/assets",
    "/api/assets/graph",
    "/api/findings",
    "/api/activity",
    "/api/reports",
]


def _seed(operator_client, *, tag: str, assets: int = 2, findings: int = 3,
          engine: str = "access_control"):
    """Create an authorized assessment with stored assets and findings."""
    name = f"phase3-{tag}-{uuid.uuid4().hex[:6]}"
    r = operator_client.post("/assessments", json={
        "name": name,
        "targets": [{"kind": "domain", "value": f"{tag}-{uuid.uuid4().hex[:4]}.example.test"}],
    })
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    r = operator_client.post(f"/assessments/{aid}/authorize", json={"intensity": "safe"})
    assert r.status_code == 200, r.text

    s = SessionLocal()
    try:
        from artex.models import Target
        target = s.query(Target).filter(Target.assessment_id == aid).one()
        now = dt.datetime.now(dt.timezone.utc)
        kept = []
        for i in range(assets):
            a = Asset(
                assessment_id=aid, scope_ref=target.value if i == 0 else "elsewhere.example.test",
                kind="host" if i == 0 else "endpoint",
                value=f"{tag}-asset-{i}.{uuid.uuid4().hex[:4]}.example.test",
                attributes={"server": "test"},
                confidence=Confidence.discovered, discovered_at=now,
            )
            s.add(a)
            s.flush()
            kept.append(a)
        for i in range(findings):
            s.add(Finding(
                assessment_id=aid, asset_id=kept[i % len(kept)].id if kept else None,
                engine=engine, title=f"{tag} finding {i}",
                severity=[Severity.low, Severity.high, Severity.critical][i % 3],
                confidence=Confidence.discovered,
                verification_status="confirmed" if i == 0 else "unverified",
                scope_ref=target.value,
            ))
        s.commit()
        return {"assessment_id": aid, "target": target.value, "target_id": target.id,
                "asset_ids": [a.id for a in kept], "name": name}
    finally:
        s.close()


# ---- role access ------------------------------------------------------------

@pytest.mark.parametrize("path", ROUTES)
def test_routes_require_a_session(client, path):
    r = client.get(path)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


@pytest.mark.parametrize("path", ROUTES)
def test_reviewer_can_read(reviewer_client, path):
    assert reviewer_client.get(path).status_code == 200


def test_operator_can_read(operator_client):
    for path in ROUTES:
        assert operator_client.get(path).status_code == 200


# ---- overview ---------------------------------------------------------------

def test_overview_shape_and_no_invented_fields(operator_client):
    body = operator_client.get("/api/overview").json()
    assert set(body) == {
        "runs_active", "runs_completed", "authorized_targets", "assets",
        "findings_total", "findings_by_severity", "findings_verified",
        "findings_unverified", "recent_activity", "latest_reports", "health",
    }
    # No worker registry exists yet, so no worker field is returned.
    assert "workers" not in body and "workers_running" not in body
    assert set(body["findings_by_severity"]) == {"info", "low", "medium", "high", "critical"}
    assert body["health"]["database"] == "ok"
    assert body["health"]["disk_writable"] is True
    assert isinstance(body["health"]["ai_providers_configured"], bool)
    assert body["health"]["ai_mode"] == "offline"
    assert not any("key" in k.lower() or "secret" in k.lower() for k in body["health"])


def test_overview_counts_reflect_stored_rows(operator_client):
    before = operator_client.get("/api/overview").json()
    seeded = _seed(operator_client, tag="ov", assets=2, findings=3)
    assert operator_client.post("/api/reports/generate", json={
        "assessment_id": seeded["assessment_id"], "type": "access_control"}).status_code == 201
    after = operator_client.get("/api/overview").json()

    assert after["authorized_targets"] >= before["authorized_targets"] + 1
    assert after["assets"] == before["assets"] + 2
    assert after["findings_total"] == before["findings_total"] + 3
    assert after["findings_verified"] >= before["findings_verified"] + 1
    assert after["findings_unverified"] >= before["findings_unverified"] + 2
    for level in ("low", "high", "critical"):
        assert after["findings_by_severity"][level] > before["findings_by_severity"][level]
    assert any(item["assessment_id"] == seeded["assessment_id"]
               for item in after["recent_activity"])
    assert any(r["assessment_id"] == seeded["assessment_id"]
               for r in after["latest_reports"])


# ---- targets ----------------------------------------------------------------

def test_target_list_and_detail(operator_client):
    seeded = _seed(operator_client, tag="tgt", assets=2, findings=1)
    body = operator_client.get("/api/targets", params={"search": "tgt-"}).json()
    item = next(i for i in body["items"] if i["id"] == seeded["target_id"])
    assert item["scope_status"] == "authorized"
    assert item["assessment_id"] == seeded["assessment_id"]
    assert item["authorization"]["approved_by"].startswith("operator:")
    assert item["authorization"]["id"]
    assert item["last_activity"]

    detail = operator_client.get(f"/api/targets/{seeded['target_id']}").json()
    assert detail["value"] == seeded["target"]
    assert {a["id"] for a in detail["assets"]} == set(seeded["asset_ids"])


def test_target_filters_sort_and_pagination(operator_client):
    _seed(operator_client, tag="pg", assets=1, findings=0)
    _seed(operator_client, tag="pg", assets=1, findings=0)
    body = operator_client.get("/api/targets", params={
        "search": "pg-", "scope": "authorized", "sort": "value", "order": "desc",
        "page": 1, "page_size": 1,
    }).json()
    assert body["page"] == 1 and body["page_size"] == 1
    assert body["total"] >= 1 and len(body["items"]) == 1
    second = operator_client.get("/api/targets", params={
        "search": "pg-", "sort": "value", "order": "desc", "page": 2, "page_size": 1,
    }).json()
    assert second["total"] == body["total"] >= 2
    assert second["items"][0]["id"] != body["items"][0]["id"]

    draft = operator_client.get("/api/targets", params={"scope": "draft"}).json()
    assert all(i["scope_status"] == "draft" for i in draft["items"])


def test_unknown_ids_and_bad_parameters(operator_client):
    r = operator_client.get("/api/targets/does-not-exist")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"

    r = operator_client.get(f"/api/targets/{uuid.uuid4().hex}")
    assert r.status_code == 404
    assert r.json()["error"] == {"code": "not_found", "message": "target not found"}

    r = operator_client.get("/api/assets", params={"page_size": 101})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"

    r = operator_client.get("/api/targets", params={"scope": "bogus"})
    assert r.status_code == 422


# ---- assets -----------------------------------------------------------------

def test_asset_list_shape_and_scope(operator_client):
    seeded = _seed(operator_client, tag="asset", assets=2, findings=2)
    body = operator_client.get("/api/assets", params={
        "search": "asset-0.", "sort": "value", "order": "asc",
    }).json()
    assert body["total"] >= 1
    item = next(i for i in body["items"] if i["id"] == seeded["asset_ids"][0])
    assert set(item) == {"id", "kind", "value", "target", "target_id", "assessment_id",
                         "scope_ref", "scope_status", "confidence", "discovered_at",
                         "findings_count"}
    assert item["scope_status"] == "in_scope"
    assert item["kind"] == "host"
    assert item["discovered_at"]
    assert item["findings_count"] >= 1

    in_scope = operator_client.get("/api/assets", params={"scope": "in_scope"}).json()
    assert all(i["scope_status"] == "in_scope" for i in in_scope["items"])
    hosts = operator_client.get("/api/assets", params={"type": "host"}).json()
    assert all(i["kind"] == "host" for i in hosts["items"])


def test_asset_detail_and_404(operator_client):
    seeded = _seed(operator_client, tag="adt", assets=1, findings=1)
    aid = seeded["asset_ids"][0]
    body = operator_client.get(f"/api/assets/{aid}").json()
    assert body["id"] == aid
    assert body["attributes"] == {"server": "test"}
    assert len(body["findings"]) == 1 and body["findings"][0]["severity"] == "low"

    r = operator_client.get(f"/api/assets/{uuid.uuid4().hex}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_asset_graph_shape_and_cap(operator_client):
    seeded = _seed(operator_client, tag="grf", assets=2, findings=1)
    body = operator_client.get("/api/assets/graph").json()
    assert body["generated_from"] == "stored_targets_and_assets"
    assert body["capped"] is False
    ids = {n["id"] for n in body["nodes"]}
    assert f"target:{seeded['target_id']}" in ids
    assert f"asset:{seeded['asset_ids'][0]}" in ids
    node = next(n for n in body["nodes"] if n["id"] == f"target:{seeded['target_id']}")
    assert node["type"] == "target" and node["scope_status"] == "in_scope"
    assert node["detail_url"] == f"/assets/{seeded['target_id']}"
    edge = next(e for e in body["edges"] if e["target"] == f"asset:{seeded['asset_ids'][0]}")
    assert edge["source"] == f"target:{seeded['target_id']}"
    assert edge["kind"] == "scoped_to"


# ---- findings ---------------------------------------------------------------

def test_finding_list_summary_and_filters(operator_client):
    _seed(operator_client, tag="fnd", assets=1, findings=3)
    body = operator_client.get("/api/findings", params={"search": "fnd finding"}).json()
    assert body["total"] == 3
    assert body["summary"]["total"] == 3
    assert body["summary"]["verified"] == 1
    assert body["summary"]["unverified"] == 2
    assert body["summary"]["by_severity"]["high"] == 1
    assert body["summary"]["by_engine"]["access_control"] == 3

    high = operator_client.get("/api/findings", params={"search": "fnd finding",
                                                        "severity": "high"}).json()
    assert high["total"] == 1 and high["items"][0]["severity"] == "high"

    verified = operator_client.get("/api/findings", params={"search": "fnd finding",
                                                            "verification": "verified"}).json()
    assert verified["total"] == 1 and verified["items"][0]["verified"] is True

    sorted_by_sev = operator_client.get("/api/findings", params={
        "search": "fnd finding", "sort": "severity", "order": "desc"}).json()
    assert sorted_by_sev["items"][0]["severity"] == "critical"


def test_finding_detail(operator_client):
    seeded = _seed(operator_client, tag="fdt", assets=1, findings=1)
    lst = operator_client.get("/api/findings", params={"search": "fdt finding"}).json()
    fid = lst["items"][0]["id"]
    body = operator_client.get(f"/api/findings/{fid}").json()
    assert body["id"] == fid
    assert body["assessment_id"] == seeded["assessment_id"]
    assert body["target"] == seeded["target"]
    assert body["evidence"] == []

    r = operator_client.get(f"/api/findings/{uuid.uuid4().hex}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


# ---- activity and reports ---------------------------------------------------

def test_activity_is_newest_first_and_paginated(operator_client):
    _seed(operator_client, tag="act", assets=1, findings=0)
    body = operator_client.get("/api/activity", params={"page_size": 5}).json()
    assert body["total"] >= 2 and len(body["items"]) == 5
    stamps = [i["created_at"] for i in body["items"]]
    assert stamps == sorted(stamps, reverse=True)
    assert {"id", "actor", "action", "decision", "assessment_id", "detail"} <= set(body["items"][0])
    page2 = operator_client.get("/api/activity", params={"page": 2, "page_size": 5}).json()
    assert page2["items"][0]["id"] != body["items"][0]["id"]


def test_reports_list_reads_stored_records(operator_client):
    seeded = _seed(operator_client, tag="rep", assets=1, findings=2)
    # No record exists until a report is generated.
    before = operator_client.get("/api/reports").json()
    assert not any(r["assessment_id"] == seeded["assessment_id"] for r in before["items"])

    created = operator_client.post("/api/reports/generate", json={
        "assessment_id": seeded["assessment_id"], "type": "access_control"})
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["type"] == "access_control" and item["target"] == seeded["target"]
    assert item["format"] == "html+json" and item["generated_by"].startswith("operator:")

    body = operator_client.get("/api/reports").json()
    listed = next(r for r in body["items"] if r["id"] == item["id"])
    assert listed["created_at"]

    html = operator_client.get(listed["download_url"])
    assert html.status_code == 200 and "text/html" in html.headers["content-type"]
    assert "Access-Control Exposure Report" in html.text
    js = operator_client.get(listed["json_url"])
    assert js.status_code == 200 and "application/json" in js.headers["content-type"]
    assert js.json()["assessment_id"] == seeded["assessment_id"]

    # The legacy live endpoints still work.
    legacy = operator_client.get(
        f"/assessments/{seeded['assessment_id']}/access-control/report.html")
    assert legacy.status_code == 200
