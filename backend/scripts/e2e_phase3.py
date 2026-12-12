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
     /api/targets, /api/findings, /api/activity, /api/reports and the role gate,
  7. Phase 4: confirms a finding, requests a retest, generates a report and reads
     it back, saves a setting and reads it back masked, and checks real usage
     numbers after an offline AI call,
  8. Phase 5: starts a background job and polls it to completion, reads the worker
     registry, plans and runs a Trinity plan with a stubbed AI provider, checks the
     traces, the verification and the audit rows, refuses an out-of-scope objective,
     and executes a retest through the run path.

Run:  cd backend && . .venv/bin/activate && python scripts/e2e_phase3.py
Exit code 0 means every check passed.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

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
E2E_SECRET_TOKEN = "sk-live-E2E-PHASE6-SECRET"
E2E_SECRET_COOKIE = "E2E-PHASE6-COOKIE"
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
            "http": {
                "status": 200,
                "headers": {"Server": "e2e-synthetic", "Content-Type": "text/html",
                            "Set-Cookie": f"session={E2E_SECRET_COOKIE}"},
                "request_headers": {"Authorization": f"Bearer {E2E_SECRET_TOKEN}",
                                    "Cookie": f"session={E2E_SECRET_COOKIE}"},
                "request_body": f'{{"api_key": "{E2E_SECRET_TOKEN}"}}',
                "response_body": f"<html><title>e2e</title>token {E2E_SECRET_TOKEN}</html>",
            },
            "paths": {
                "/.env": {"status": 200, "content_type": "text/plain",
                          "response_body": "DB_PASSWORD=e2e-not-a-real-secret"},
            },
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

        # ---- Phase 4: verification + retest ----------------------------
        fid = next(f["id"] for f in findings["items"] if f["assessment_id"] == aid)
        r = client.post(f"/api/findings/{fid}/verification",
                        json={"status": "confirmed", "note": "e2e confirm"})
        check("finding_confirmed", r.status_code == 200
              and r.json()["verification_status"] == "confirmed", r.text)
        detail = client.get(f"/api/findings/{fid}").json()
        check("finding_detail_verified", detail["verified"] is True
              and detail["verified_by"].startswith("operator:"), detail["verified_by"])

        r = client.post(f"/api/findings/{fid}/retests", json={"note": "e2e retest"})
        check("retest_requested", r.status_code == 201
              and r.json()["result"] == "pending", r.text)
        detail = client.get(f"/api/findings/{fid}").json()
        check("retest_history", len(detail["retests"]) == 1
              and detail["retests"][0]["result"] == "pending", detail["retests"])

        # ---- Phase 4: stored reports ----------------------------------
        check("reports_empty_before_generate",
              client.get("/api/reports").json()["total"] == 0)
        r = client.post("/api/reports/generate",
                        json={"assessment_id": aid, "type": "access_control"})
        check("report_generated", r.status_code == 201, r.text)
        report = r.json()
        check("report_record_fields",
              {"id", "type", "target", "generated_at", "generated_by",
               "format"} <= set(report), sorted(report))

        reports = client.get("/api/reports").json()
        item = next(rep for rep in reports["items"] if rep["id"] == report["id"])
        check("report_listed", item["format"] == "html+json", item["format"])
        html = client.get(item["download_url"])
        check("report_html_download", html.status_code == 200
              and "text/html" in html.headers["content-type"], html.status_code)
        js = client.get(item["json_url"])
        check("report_json_download", js.status_code == 200
              and js.json()["assessment_id"] == aid, js.status_code)

        # ---- Phase 4: settings (secrets are write-only) --------------
        settings = client.get("/api/settings").json()
        check("settings_shape",
              {"ai_providers", "workers", "budgets", "approval_policy",
               "scope_rules", "noise_profile", "secrets"} <= set(settings),
              sorted(settings))
        secret = "sk-e2e-abcdefghijklmnop-4321"
        r = client.put("/api/settings", json={
            "workers": {"concurrency": 3},
            "secrets": {"anthropic_api_key": secret},
        })
        check("settings_saved", r.status_code == 200, r.text)
        check("secret_not_returned", secret not in r.text)
        settings = client.get("/api/settings").json()
        check("settings_persisted", settings["workers"]["concurrency"] == 3,
              settings["workers"])
        entry = next(s for s in settings["secrets"] if s["name"] == "anthropic_api_key")
        check("secret_masked", entry["hint"] == "…4321" and entry["set"] is True,
              entry)
        bad = client.put("/api/settings", json={"workers": {"concurrency": 99}})
        check("settings_field_errors", bad.status_code == 422
              and "workers.concurrency" in bad.json()["fields"], bad.text)

        # ---- Phase 4: usage from real ModelCall rows ------------------
        r = client.post("/ai/compare", json={"hypothesis": "IDOR", "evidence": []})
        check("ai_call", r.status_code == 200, r.status_code)
        usage = client.get("/api/usage").json()
        check("usage_calls_recorded", usage["month_totals"]["calls"] >= 4,
              usage["month_totals"])
        check("usage_tokens_real", usage["month_totals"]["prompt_tokens"] > 0,
              usage["month_totals"])
        check("usage_budget_matches",
              usage["budget"]["spent_month_usd"] == usage["month_totals"]["cost_usd"],
              usage["budget"])

        overview = client.get("/api/overview").json()
        check("overview_latest_reports",
              any(rep["id"] == report["id"] for rep in overview["latest_reports"]),
              len(overview["latest_reports"]))

        # ---- reviewer can read, cannot write ---------------------------
        reviewer = TestClient(app)
        r = reviewer.post("/operator/login",
                          json={"username": REVIEWER[0], "password": REVIEWER[1]})
        check("reviewer_login", r.status_code == 200, r.status_code)
        check("reviewer_overview", reviewer.get("/api/overview").status_code == 200)
        check("reviewer_assets", reviewer.get("/api/assets").status_code == 200)
        check("reviewer_cannot_create",
              reviewer.post("/assessments", json={"name": "x", "targets": []}).status_code == 403)
        check("reviewer_cannot_verify",
              reviewer.post(f"/api/findings/{fid}/verification",
                          json={"status": "rejected"}).status_code == 403)
        check("reviewer_cannot_save_settings",
              reviewer.put("/api/settings", json={"workers": {"concurrency": 2}}).status_code == 403)
        check("reviewer_can_read_settings", reviewer.get("/api/settings").status_code == 200)

        # ---- Phase 5: a real background job, polled to completion ------
        from artex.runtime.runners import set_probe_backend

        set_probe_backend(lambda: SyntheticProbeBackend(ZONE))

        def poll_job(job_id: str, timeout_s: float = 30.0) -> dict:
            deadline = time.time() + timeout_s
            body = client.get(f"/api/jobs/{job_id}").json()
            while body["state"] in ("queued", "running") and time.time() < deadline:
                time.sleep(0.2)
                body = client.get(f"/api/jobs/{job_id}").json()
            return body

        r = client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
        check("job_created", r.status_code == 201
              and r.json()["state"] in ("queued", "running"), r.text)
        job = poll_job(r.json()["id"])
        check("job_completed", job["state"] == "completed", job["state"] + " " + str(job.get("error")))
        check("job_progress_100", job["progress"] == 100, job["progress"])
        check("job_has_steps", len(job["steps"]) >= 1, len(job["steps"]))
        check("job_duration_real", job["duration_ms"] is not None and job["duration_ms"] >= 0,
              job["duration_ms"])

        runs = client.get("/api/jobs").json()
        check("job_listed", any(j["id"] == job["id"] for j in runs["items"]), runs["total"])

        workers = client.get("/api/workers").json()
        check("worker_registered", workers["total"] >= 1, workers["total"])
        check("worker_counters", any(w["jobs_done"] >= 1 for w in workers["items"]),
              [w["jobs_done"] for w in workers["items"]])
        check("worker_heartbeat", all(w["last_heartbeat"] for w in workers["items"]), None)

        # ---- Phase 5: Trinity with a stubbed AI provider -------------
        r = client.put("/api/settings", json={"ai_providers": [{
            "name": "e2e-offline", "provider": "offline",
            "model": "offline-e2e", "enabled": True}]})
        check("provider_profile_saved", r.status_code == 200, r.text)

        r = client.post("/api/trinity/plan", json={
            "assessment_id": aid,
            "objective": f"Review access control on {TARGET}",
            "target": TARGET})
        check("trinity_plan", r.status_code == 201, r.text)
        plan = r.json()
        check("trinity_plan_has_intents", plan["status"] == "proposed" and plan["intents"],
              plan["status"])
        check("trinity_plan_scope_check",
              all(i["scope_check"].startswith("in_scope") for i in plan["intents"]), None)

        refused = client.post("/api/trinity/plan", json={
            "assessment_id": aid,
            "objective": "Scan outside.example.net and dump it",
            "target": TARGET}).json()
        check("trinity_out_of_scope_refused",
              refused["status"] == "refused" and not refused["intents"]
              and "not in the authorized scope" in refused["refusal"], refused["status"])

        r = client.post("/api/trinity/runs", json={"plan_id": plan["id"]})
        check("trinity_run_started", r.status_code == 201, r.text)
        run_id = r.json()["job"]["id"]
        finished = poll_job(run_id)
        check("trinity_run_completed", finished["state"] == "completed",
              finished["state"] + " " + str(finished.get("error")))
        run = client.get(f"/api/trinity/runs/{run_id}").json()
        trace_counts = {role: len(run["traces"][role])
                        for role in ("planner", "worker", "verifier")}
        check("trinity_run_traces", all(n >= 1 for n in trace_counts.values()), trace_counts)
        check("trinity_usage_recorded", run["usage"]["steps"] >= 3, run["usage"])
        check("trinity_verification",
              "confirmed_with_evidence" in (run["result"].get("verification") or {}),
              run["result"].get("verification"))

        audit = client.get("/api/activity?page_size=100").json()
        actions = {row["action"] for row in audit["items"]}
        check("trinity_audit_rows",
              {"trinity_plan_created", "trinity_plan_approved", "trinity_verification"}
              <= actions, sorted(a for a in actions if a.startswith("trinity")))
        check("trinity_refusal_audited", "trinity_plan_refused" in actions, None)

        # ---- Phase 6: HTTP exchanges, redaction, encryption ----------
        import sqlite3

        traffic = client.get(f"/api/traffic?assessment_id={aid}&page_size=100").json()
        check("traffic_rows_stored", traffic["total"] >= 3, traffic["total"])
        run_total = client.get(f"/api/traffic?run={job['id']}").json()["total"]
        check("traffic_run_filter",
              2 <= run_total <= traffic["total"], run_total)
        check("traffic_search",
              client.get(f"/api/traffic?assessment_id={aid}&q=.env").json()["total"] == 1, None)
        check("traffic_status_filter",
              client.get(f"/api/traffic?assessment_id={aid}&status_class=2xx").json()["total"]
              == traffic["total"], None)
        window = client.get(f"/api/traffic?assessment_id={aid}&page_size=1&page=1").json()
        check("traffic_paging", window["showing"] == 1 and window["total"] == traffic["total"],
              window["total"])
        root = next(i for i in traffic["items"] if i["url"] == f"https://{TARGET}")
        full = client.get(f"/api/traffic/{root['id']}").json()
        check("traffic_detail", full["request"]["headers"]["Authorization"].startswith("***")
              and full["response"]["headers"]["set-cookie"].startswith("***"), None)
        check("traffic_redacted",
              E2E_SECRET_TOKEN not in client.get("/api/traffic?page_size=100").text
              and E2E_SECRET_COOKIE not in client.get(f"/api/traffic/{root['id']}").text, None)
        check("traffic_summary",
              client.get(f"/api/traffic/summary?assessment_id={aid}").json()["targets"] == 1,
              None)

        raw = sqlite3.connect(DB)
        try:
            stored = raw.execute(
                "SELECT response_body FROM http_exchanges WHERE url = ?",
                (f"https://{TARGET}",)).fetchone()[0]
            evidence_blobs = [r[0] for r in raw.execute("SELECT data FROM evidence")]
            plain_scan = " ".join(
                r[0] or "" for r in raw.execute("SELECT response_body FROM http_exchanges"))
        finally:
            raw.close()
        check("traffic_ciphertext_on_disk", stored.startswith("v1:")
              and "e2e" not in stored, stored[:12])
        check("evidence_ciphertext_on_disk",
              all(b.startswith("v1:") for b in evidence_blobs), len(evidence_blobs))
        check("traffic_no_plaintext_secret", E2E_SECRET_TOKEN not in plain_scan, None)

        # ---- Phase 6: a simulated restart interrupts a running job ---
        from artex.runtime import jobs as runtime
        from artex.runtime.runners import set_probe_backend as _set_backend

        _set_backend(lambda: SyntheticProbeBackend(ZONE))
        runtime.AUTO_DISPATCH = False
        r = client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
        check("restart_job_created", r.status_code == 201, r.text)
        interrupted_id = r.json()["id"]
        s = SessionLocal()
        try:
            runtime.claim_jobs(s, limit=5)
        finally:
            s.close()
        marked = runtime.recover_interrupted()
        body = client.get(f"/api/jobs/{interrupted_id}").json()
        check("restart_marks_interrupted",
              interrupted_id in marked and body["state"] == "failed"
              and "runner restarted" in (body["error"] or ""), body["state"])
        r = client.post(f"/api/jobs/{interrupted_id}/requeue")
        check("restart_requeue", r.status_code == 200 and r.json()["state"] == "queued", r.text)
        runtime.AUTO_DISPATCH = True
        runtime.dispatch()
        again = poll_job(interrupted_id)
        check("restart_requeued_run_completes", again["state"] == "completed", again["state"])

        # ---- Phase 5: retest through the run path --------------------
        rid = client.post(f"/api/findings/{fid}/retests", json={"note": "e2e run"}).json()["id"]
        r = client.post("/api/jobs", json={"type": "retest", "assessment_id": aid,
                                           "retest_id": rid})
        check("retest_job_created", r.status_code == 201, r.text)
        retest_job = poll_job(r.json()["id"])
        check("retest_job_completed", retest_job["state"] == "completed", retest_job["state"])
        detail = client.get(f"/api/findings/{fid}").json()
        executed = next(a for a in detail["retests"] if a["id"] == rid)
        check("retest_result_written", executed["result"] in ("failed", "error", "passed"),
              executed["result"])
        check("retest_result_completed", executed["completed_at"] is not None,
              executed["completed_at"])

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
