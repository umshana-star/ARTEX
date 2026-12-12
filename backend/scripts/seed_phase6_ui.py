"""Seed a local DB for the Phase 6 traffic browser check — local only, no network.

Writes /tmp/p6ui.db with an operator, an authorized lab target, two discovery
runs (one with a secret header and body, so the redaction is visible), and one
failed job for the re-queue action.

Run:  cd backend && . .venv/bin/activate && python scripts/seed_phase6_ui.py
Then: ARTEX_DATABASE_URL=sqlite:////tmp/p6ui.db ARTEX_AI_MODE=offline ARTEX_ENV=dev
"""
from __future__ import annotations

import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

DB = "/tmp/p6ui.db"
if os.path.exists(DB):
    os.remove(DB)
os.environ["ARTEX_DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["ARTEX_AI_MODE"] = "offline"
os.environ["ARTEX_ENV"] = "dev"

from artex.auth.service import ensure_operator  # noqa: E402
from artex.db import SessionLocal, init_db  # noqa: E402
from artex.engines.discovery import SyntheticProbeBackend  # noqa: E402
from artex.models import Assessment, Authorization, Target  # noqa: E402
from artex.runtime import jobs as runtime  # noqa: E402
from artex.runtime.runners import set_probe_backend  # noqa: E402
from artex.traffic import record_exchange  # noqa: E402

TARGET = "phase6.local.test"
API_HOST = f"api.{TARGET}"
ZONE = {"hosts": {
    TARGET: {
        "addresses": ["127.0.0.1"], "ports": [443],
        "http": {
            "status": 200,
            "headers": {"Server": "phase6-demo", "Content-Type": "text/html",
                        "Set-Cookie": "session=demo-cookie-value"},
            "request_headers": {"Authorization": "Bearer sk-demo-1234567890",
                                "Accept": "*/*"},
            "request_body": '{"api_key": "demo-api-key-value", "page": 1}',
            "response_body": "<html><title>Phase 6 demo</title><body>"
                             "<h1>Demo surface</h1></body></html>",
        },
        "paths": {
            "/openapi.json": {"status": 200, "content_type": "application/json",
                              "response_body": '{"openapi": "3.0.0", "title": "demo"}'},
            "/.env": {"status": 200, "content_type": "text/plain",
                      "response_body": "APP_ENV=demo\nDEBUG=false"},
            "/server-status": {"status": 401, "content_type": "text/plain",
                               "response_body": "authentication required"},
        },
        "tls": {"protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
                "issuer": "Demo CA", "subject": TARGET, "not_after": "2030-01-01"},
    },
    API_HOST: {
        "addresses": ["127.0.0.1"], "ports": [443],
        "http": {"status": 200, "headers": {"Server": "phase6-api"},
                 "response_body": '{"status": "ok"}'},
        "paths": {"/openapi.json": {"status": 200, "content_type": "application/json",
                                    "response_body": '{"openapi": "3.0.0"}'}},
        "tls": {"protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
                "issuer": "Demo CA", "subject": API_HOST, "not_after": "2030-01-01"},
    },
}}


def main() -> None:
    init_db()
    s = SessionLocal()
    ensure_operator(s, "kwanda", "test-pass-12345")
    a = Assessment(name="Phase 6 traffic check")
    a.targets.append(Target(kind="domain", value=TARGET))
    s.add(a)
    s.flush()
    s.add(Authorization(assessment_id=a.id, approved_by="kwanda", scope_hash="h",
                        intensity="safe", operator_id="ui"))
    s.commit()
    aid = a.id
    s.close()

    set_probe_backend(lambda: SyntheticProbeBackend(ZONE))
    runtime.AUTO_DISPATCH = False

    for _ in range(2):
        s = SessionLocal()
        job = runtime.create_job(s, job_type="discovery", assessment_id=aid,
                                 target=TARGET, actor="operator:kwanda")
        s.close()
        runtime.claim_jobs(SessionLocal())
        runtime.execute_job(job.id)

    # One failed request, so the inspector shows an error row too.
    s = SessionLocal()
    record_exchange(
        s, assessment_id=aid, target=TARGET, method="GET",
        url=f"https://{TARGET}/health", run_id=job.id,
        request_headers={"Accept": "application/json"},
        response_status=None, duration_ms=1500,
        error="connect timeout after 5 s")
    s.commit()
    s.close()

    # A failed job, so Operations shows the re-queue action.
    s = SessionLocal()
    failed = runtime.create_job(s, job_type="discovery", assessment_id=aid,
                                target=TARGET, actor="operator:kwanda")
    failed.state = "running"
    s.commit()
    s.close()
    runtime.recover_interrupted()

    print("seeded", aid, job.id, failed.id)


if __name__ == "__main__":
    main()
