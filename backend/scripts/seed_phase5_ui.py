"""Seed a local DB for the Phase 5 browser check — local only, no network.

Writes /tmp/p5ui.db with an operator, an authorized lab target, a completed
discovery job, a Trinity plan and run, and one queued job.

Run:  cd backend && . .venv/bin/activate && python scripts/seed_phase5_ui.py
Then: ARTEX_DATABASE_URL=sqlite:////tmp/p5ui.db ARTEX_AI_MODE=offline ARTEX_ENV=dev
"""
from __future__ import annotations

import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

DB = "/tmp/p5ui.db"
if os.path.exists(DB):
    os.remove(DB)
os.environ["ARTEX_DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["ARTEX_AI_MODE"] = "offline"
os.environ["ARTEX_ENV"] = "dev"

from artex.ai.settings_profiles import router_for_session  # noqa: E402
from artex.auth.service import ensure_operator  # noqa: E402
from artex.db import SessionLocal, init_db  # noqa: E402
from artex.engines.discovery import SyntheticProbeBackend  # noqa: E402
from artex.models import Assessment, Authorization, Target  # noqa: E402
from artex.runtime import jobs as runtime  # noqa: E402
from artex.runtime.runners import set_probe_backend  # noqa: E402
from artex.trinity.service import approve_plan, build_plan, start_run  # noqa: E402

TARGET = "phase5.local.test"
ZONE = {"hosts": {TARGET: {
    "addresses": ["127.0.0.1"], "ports": [443],
    "http": {"status": 200, "headers": {"Server": "phase5-demo"}},
    "tls": {"protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
            "issuer": "Demo CA", "subject": TARGET, "not_after": "2030-01-01"}}}}

init_db()
s = SessionLocal()
ensure_operator(s, "kwanda", "test-pass-12345")
a = Assessment(name="Phase 5 UI check")
a.targets.append(Target(kind="domain", value=TARGET))
s.add(a)
s.flush()
s.add(Authorization(assessment_id=a.id, approved_by="kwanda", scope_hash="h",
                    intensity="safe", operator_id="ui"))
s.commit()
aid = a.id
s.close()

set_probe_backend(lambda: SyntheticProbeBackend(ZONE))

# A completed background discovery job (fills the worker registry).
s = SessionLocal()
job = runtime.create_job(s, job_type="discovery", assessment_id=aid, target=TARGET,
                         actor="operator:kwanda")
s.close()
runtime.claim_jobs(SessionLocal())
runtime.execute_job(job.id)

# A Trinity plan and a completed run.
s = SessionLocal()
plan = build_plan(s, assessment_id=aid, objective="Review access control and confirm evidence",
                  target=TARGET, actor="operator:kwanda", router=router_for_session(s))
plan = approve_plan(s, plan_id=plan.id, actor="operator:kwanda")
trinity_job = start_run(s, plan=plan, actor="operator:kwanda")
s.close()
runtime.claim_jobs(SessionLocal())
runtime.execute_job(trinity_job.id)

# A queued job, so Operations shows a non-terminal state.
s = SessionLocal()
runtime.AUTO_DISPATCH = True
runtime.create_job(s, job_type="discovery", assessment_id=aid, target=TARGET,
                   actor="operator:kwanda")
s.close()
print("seeded", aid, job.id, trinity_job.id)
