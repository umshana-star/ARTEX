# ARTEX — AI Security Research Intelligence Platform

ARTEX is an **authorized** application-security assessment platform that combines
deterministic security tooling with a multi-model AI reasoning layer (ASRI —
ARTEX Security Research Intelligence).

> **Authorized use only.** ARTEX is built for security assessments you are
> explicitly permitted to run. Every assessment is bound to an auditable
> authorization record and a target allowlist. The execution engine enforces
> scope and safety deterministically — no AI model can widen scope, bypass
> authorization, or trigger a test outside the approved target set.

## Status

Phase 1 (foundation) is implemented and tested:

- FastAPI backend with config, DB models, and schemas
- **Deterministic authorization & scope-enforcement core** (`artex.authorization`)
- **ASRI multi-model layer**: config-driven **model registry** (add / enable /
  disable / replace models without code changes), provider factory, model
  router, and the cross-model comparison engine (agreement / disagreement /
  unsupported assumptions / missing evidence / additional tests)
- Pluggable AI providers (Claude API, Modal-hosted open-weight models) with a
  deterministic offline provider so the system runs and is testable with **no**
  external credentials
- Test suite (`backend/tests`) — **307 tests**, green on SQLite and Postgres

**Phase 2 (Public Attack-Surface Discovery)** is implemented and tested: a
working discovery engine (DNS → ports → HTTP fingerprint → TLS → API docs →
sensitive files) over an injectable probe backend, every probe gated by the
authorization core, rate-limited, audited, evidence-recorded, and ASRI-analyzed.
See `docs/DISCOVERY.md`.

**Phase 5 (Controlled-validation gate + evidence)** is implemented and tested,
including the security-hardening layer: **server-side operator authentication**
(single designated operator; identity derived server-side, fail-closed),
**secured operator REST endpoints**, and **Alembic migrations** (clean install +
existing-DB upgrade + rollback). The gate supports operator-granted controlled
writes against approved, isolated, non-production test environments only
(production is read-only; fail-closed on ambiguity), with deterministic evidence
redaction and a write ledger. See `docs/SECURITY.md`,
`docs/adr/ADR-0009-controlled-validation-gate.md`, `docs/PHASE5_SPEC.md`,
`docs/MIGRATIONS.md`.

**Phase 6 (Unauthorized-exposure detection)** is implemented and tested: real
source-to-handler access-control analysis (AST, FastAPI/Flask) detecting missing
auth, BFLA, BOLA/IDOR, mass assignment and excessive exposure with exact
file:line; exposure-path reconstruction; runtime verification with controlled
personas (read-only by default, writes still through the Phase 5 gate); and a
sanitized company demonstration report (JSON + HTML). See
`docs/ACCESS_CONTROL.md`.

**Black-box discovery (no source upload):** the operator supplies an authorized
URL and ARTEX independently discovers the externally observable architecture
(crawl, JS/API extraction, OpenAPI/GraphQL, auth observation, fingerprint,
provenance graph) — every fetch through the gate-guarded SSRF-hardened backend,
operator-initiated and audited. See `docs/BLACKBOX.md`.

**Phase 7 (Real-world application intelligence)** is in progress: multi-framework
source parsers (Python AST + Express/Go structural; Java/PHP detected-not-parsed),
an **autonomous orchestrator** that chains discovery → source analysis →
prioritization → operator-approved validation → report (the deterministic gate
stays the final authority), and reporting that clearly separates **real-target**
from **fixture** findings. No external target has been contacted. See
`docs/PHASE7.md`.

**Phase 2 (security foundation + dashboard shell)** is implemented: assessment
creation/authorization and discovery start are operator-only (identity from the
session, never the request body), read routes require an authenticated account,
login attempts are throttled, CORS is configured per origin, and the Next.js
app shell with all ten sections lives in `web/`. Sections are honest
"not built yet" states — no sample data. See `docs/AUDIT.md`,
`docs/TRINITY_PLAN.md` and `docs/SECURITY.md`.

**Phase 7 release (Postgres, Compose, CI):** the API runs on Postgres through
`psycopg`, with the schema built by the Alembic chain `0001` → `0006` and a
connection pool (`pool_size`, `max_overflow`, `pool_recycle`, `pre_ping`).
`infra/docker-compose.yml` starts Postgres, the API and the web app; the evidence
key and the database password come from the environment and compose refuses to
start without them. `.github/workflows/ci.yml` runs pytest on SQLite and on a
Postgres service, the e2e script, the typecheck and the production build.
See `docs/POSTGRES.md` and the full release record in `docs/FINAL_REPORT.md`.

Remaining work (section content, Trinity AI roles, evidence/traffic views,
reports, settings, retesting automation, more framework parsers) is tracked in
`docs/CHECKLIST.md`.

## Quickstart (backend, no credentials needed)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                 # 307 tests against SQLite + offline AI provider
ARTEX_OPERATOR_USERNAME=operator ARTEX_OPERATOR_PASSWORD='change-me-now' \
  uvicorn artex.main:app --reload
# open http://127.0.0.1:8000/docs
```

## Quickstart (web app)

```bash
cd web
npm install
# backend must be running on :8000 (see above)
ARTEX_API_URL=http://127.0.0.1:8000 npm run dev
# open http://localhost:3000 — sign in with the operator account
```

All API calls from the browser go to `/api/artex/*` on the web origin. A Next.js
route handler proxies them to FastAPI, forwards the HttpOnly session cookie and
removes the bearer token from the login response body. `npm run build` produces
the production build.

## Run the whole stack

```bash
cd infra
export ARTEX_EVIDENCE_KEY=$(openssl rand -hex 32)
export POSTGRES_PASSWORD=$(openssl rand -hex 16)
docker compose up --build -d
# open http://localhost:3000
```

Only the web port is published. The API applies migrations at startup.

## Key documents

- `docs/FINAL_REPORT.md` — the release record: what was built, every check with its real output, and what is not covered
- `docs/POSTGRES.md` — connection string, pool settings, migrations, tests against Postgres

- `docs/AUDIT.md` — Phase 1 audit: real architecture, endpoints, gaps, test evidence
- `docs/TRINITY_PLAN.md` — phased plan for the TRINITY product
- `docs/ARCHITECTURE.md` — system architecture and module boundaries
- `docs/BLACKBOX.md` — black-box application discovery from an authorized URL (no source upload)
- `docs/PHASE7.md` — Phase 7 multi-framework intelligence & autonomous orchestrator (stage status)
- `docs/ACCESS_CONTROL.md` — Phase 6 unauthorized-exposure detection & demonstration
- `docs/SECURITY.md` — operator authentication model + privileged-endpoint controls
- `docs/MIGRATIONS.md` — Alembic migrations, upgrade and backup/rollback procedures
- `docs/DISCOVERY.md` — Phase 2 public attack-surface discovery engine & API
- `docs/ADD_A_MODEL.md` — how to add/enable/replace an AI model via config, no code changes
- `docs/MODEL_POLICY.md` — AI model policy, incl. the abliterated-model decision
- `docs/DEPLOYMENT.md` — deployment, Modal, cost control (< $100/mo target)
- `docs/CHECKLIST.md` — phase-by-phase implementation checklist
- `docs/DECISIONS.md` — architectural decision log

## Safety posture (summary)

- Authorization record required before any assessment can run.
- Target allowlist (domains / IPs / CIDRs) enforced deterministically.
- AI models **propose**; the deterministic engine **decides** and **executes**.
- No destructive actions, no real customer-data extraction, synthetic test data only.
- Full audit logging and evidence integrity.
