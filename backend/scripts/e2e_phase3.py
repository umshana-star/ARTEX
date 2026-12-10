"""Phase 3 end-to-end check — local only, no external network.

What it does:
  1. uses a temporary SQLite DB and the offline AI provider,
  2. starts the real FastAPI app and logs in as the operator,
  3. creates and authorizes an assessment on a clearly labelled test target
     (`phase3.local.test`),
  4. runs the real discovery pipeline against an injected synthetic probe
     backend (no sockets, no DNS, no outside host),
  5. runs the real access-control analyzer on a temporary local source tree,
  6. checks /api/overview and /api/assets return the resulting rows, plus
     /api/targets, /api/findings, /api/activity, /api/reports and the role gate.

Run:  cd backend && . .venv/bin/activate && python scripts/e2e_phase3.py
Exit code 0 means every check passed.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

# Allow `python scripts/e2e_phase3.py` from the backend directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
os.environ["ARTEX_DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["ARTEX_ENV"] = "test"
os.environ["ARTEX_AI_MODE"] = "offline"

from fastapi.testclient import TestClient  # noqa: E402

from artex.api.discovery import get_probe_backend  # noqa: E402
from artex.auth.service import create_account, ensure_operator  # noqa: E402
from artex.db import SessionLocal  # noqa: E402
from artex.engines.discovery import SyntheticProbeBackend  # noqa: E402
from artex.main import app  # noqa: E402

TARGET = "phase3.local.test"
OPERATOR = ("e2e-operator", "e2e-pass-12345")
REVIEWER = ("e2e-reviewer", "e2e-review-pass")

SOURCE = '''\
from fastapi import APIRouter, Depends
router = APIRouter()

def get_current_user(): ...

@router.get("/orders/{order_id}")
def get_order(order_id: str, user=Depends(get_current_user)):
    return db.get(Order, order_id)

@router.post("/profile")
def update_profile(data: dict):
    return User(**data)
'''

ZONE = {
    "hosts": {
        TARGET: {
            "addresses": ["127.0.0.1"],
            "ports": [443],
            "http": {"status": 200, "headers": {"Server": "e2e-synthetic"}},
            "tls": {"protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
                    "issuer": "E2E Test CA", "subject": TARGET, "not_after": "2030-01-01"},
        }
    }
}

results: dict[str, object] = {}


def check(name: str, condition: bool, detail=None) -> None:
    if not condition:
        print(f"FAIL {name}" + (f": {detail}" if detail is not None else ""))
        sys.exit(1)
    results[name] = "ok" if detail is None else detail


def main() -> int:
    app.dependency_overrides[get_probe_backend] = lambda: SyntheticProbeBackend(ZONE)

    with TestClient(app) as client:
        s = SessionLocal()
        try:
            ensure_operator(s, *OPERATOR)
            create_account(s, *REVIEWER, is_operator=False)
        finally:
            s.close()

        # ---- session and role gate -------------------------------------
        check("anonymous_overview_blocked", client.get("/api/overview").status_code == 401)

        r = client.post("/operator/login",
                        json={"username": OPERATOR[0], "password": OPERATOR[1]})
        check("operator_login", r.status_code == 200, r.status_code)

        # ---- create + authorize a labelled test assessment -------------
        r = client.post("/assessments", json={
            "name": "E2E phase3 (local test target)",
            "targets": [{"kind": "domain", "value": TARGET}],
        })
        check("assessment_created", r.status_code == 201, r.status_code)
        aid = r.json()["id"]

        r = client.post(f"/assessments/{aid}/authorize", json={"intensity": "validated"})
        check("assessment_authorized", r.status_code == 200, r.status_code)

        # ---- real discovery over the synthetic backend (no network) ----
        r = client.post(f"/assessments/{aid}/discovery", json={
            "subdomains": [], "ports": [443],
            "api_doc_paths": [], "sensitive_paths": [],
            "max_requests": 20, "run_asri": False,
        })
        check("discovery_job", r.status_code == 201, r.status_code)
        job = r.json()
        check("discovery_completed", job["status"] in ("completed", "limited"), job["status"])

        # ---- real source analysis on a temporary local tree ------------
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "app.py"), "w", encoding="utf-8") as fh:
                fh.write(SOURCE)
            r = client.post(f"/assessments/{aid}/access-control/analyze",
                            json={"source_root": root})
            check("access_control_analyze", r.status_code == 200, r.status_code)
            check("access_control_findings", r.json()["vulnerabilities"] >= 2,
                  r.json()["vulnerabilities"])

        # ---- product read API reflects the stored rows -----------------
        overview = client.get("/api/overview").json()
        check("overview_authorized_targets", overview["authorized_targets"] >= 1,
              overview["authorized_targets"])
        check("overview_assets", overview["assets"] >= 1, overview["assets"])
        check("overview_findings", overview["findings_total"] >= 2,
              overview["findings_total"])
        check("overview_runs_completed", overview["runs_completed"] >= 1,
              overview["runs_completed"])
        check("overview_health", overview["health"]["database"] == "ok",
              overview["health"])
        check("overview_recent_activity", len(overview["recent_activity"]) >= 2,
              len(overview["recent_activity"]))
        check("overview_latest_reports",
              any(rep["assessment_id"] == aid for rep in overview["latest_reports"]),
              len(overview["latest_reports"]))

        assets = client.get("/api/assets").json()
        check("assets_listed", assets["total"] >= 1, assets["total"])
        first = assets["items"][0]
        check("asset_shape",
              {"value", "kind", "scope_status", "discovered_at",
               "findings_count"} <= set(first), sorted(first))
        check("asset_scope", first["scope_status"] in ("in_scope", "out_of_scope"),
              first["scope_status"])
        check("asset_discovered_at", bool(first["discovered_at"]), first["discovered_at"])

        detail = client.get(f"/api/assets/{first['id']}").json()
        check("asset_detail", detail["id"] == first["id"], detail["id"])

        targets = client.get("/api/targets").json()
        check("targets_listed", any(t["value"] == TARGET for t in targets["items"]),
              targets["total"])

        graph = client.get("/api/assets/graph").json()
        check("graph_has_nodes", len(graph["nodes"]) >= 2, len(graph["nodes"]))
        check("graph_has_edges", len(graph["edges"]) >= 1, len(graph["edges"]))

        findings = client.get("/api/findings").json()
        check("findings_summary", findings["summary"]["total"] >= 2,
              findings["summary"]["total"])
        check("findings_have_assets",
              any(f["asset_value"] for f in findings["items"]), None)

        activity = client.get("/api/activity").json()
        check("activity_paged", activity["total"] >= 2 and len(activity["items"]) > 0,
              activity["total"])

        reports = client.get("/api/reports").json()
        item = next(rep for rep in reports["items"] if rep["assessment_id"] == aid)
        check("report_link", client.get(item["download_url"]).status_code == 200,
              item["download_url"])

        # ---- reviewer can read, cannot write ---------------------------
        reviewer = TestClient(app)
        r = reviewer.post("/operator/login",
                          json={"username": REVIEWER[0], "password": REVIEWER[1]})
        check("reviewer_login", r.status_code == 200, r.status_code)
        check("reviewer_overview", reviewer.get("/api/overview").status_code == 200)
        check("reviewer_assets", reviewer.get("/api/assets").status_code == 200)
        check("reviewer_cannot_create",
              reviewer.post("/assessments", json={"name": "x", "targets": []}).status_code == 403)

        print(json.dumps({
            "target": TARGET,
            "assessment_id": aid,
            "checks": results,
            "overview": {k: overview[k] for k in (
                "authorized_targets", "assets", "findings_total",
                "findings_verified", "findings_unverified",
                "runs_active", "runs_completed")},
            "assets_total": assets["total"],
            "findings_summary": findings["summary"],
            "activity_total": activity["total"],
            "reports_total": reports["total"],
        }, indent=2))
        print(f"\nE2E PASS — {len(results)} checks, database {DB}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
