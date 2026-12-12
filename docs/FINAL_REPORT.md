# ARTEX — final report (Phase 7 release)

Date: 11 December 2026. Branch: `trinity/phase-7-release`.

This report states what was built, what was run, and what the raw output was.
Where something could not be run in the build environment, the report says so.

## 1. What ARTEX does, end to end

ARTEX is an authorized application-security assessment platform. One operator
signs in, creates an assessment, names targets and records an authorization.
From then on every action is bound to that authorization.

1. **Scope and authorization.** `artex.authorization` checks a target against the
   allowlist and the authorization record before any probe. The check is
   deterministic. No model can widen it.
2. **Discovery.** DNS → ports → HTTP fingerprint → TLS → API docs → sensitive
   files, each probe gated, rate-limited and recorded as evidence.
3. **Source analysis.** An AST pass finds missing authentication, BFLA,
   BOLA/IDOR, mass assignment and over-exposure, with file and line.
4. **ASRI reasoning.** A multi-model layer proposes priorities and comparisons and
   writes `ModelCall` rows. Budget caps stop it.
5. **Trinity runs.** A planner proposes intents; the operator approves them; a
   worker runs only approved, in-scope intents; a verifier confirms a finding
   only with stored evidence. Each step is a `job_steps` row.
6. **Traffic.** Each outbound HTTP request becomes an `http_exchanges` row: run,
   target, method, URL, redacted headers, capped and redacted bodies, status,
   timing. The Traffic Inspector shows the list and the detail.
7. **Evidence at rest.** Evidence and bodies are AES-GCM envelopes keyed by
   `ARTEX_EVIDENCE_KEY`. A missing key in production is a startup error; a wrong
   key answers 409, not a garbled body.
8. **Reports and audit.** Reports are stored and downloadable as HTML and JSON.
   `AuditEvent` is append-only and shown in Activity.

## 2. Phase-by-phase evidence

| Phase | What it delivered | Evidence |
| --- | --- | --- |
| 1 | Auth/scope core, ASRI registry and router, offline provider | 233 tests at the time; green in today's 307 |
| 2 | Discovery engine over an injectable probe backend | `docs/DISCOVERY.md` |
| 3 | Product read API and the ten-section web shell | `docs/AUDIT.md`, product API tests |
| 4 | Findings, retests, reports, settings, usage, redaction | phase 4 tests |
| 5 | Jobs, workers, Trinity plan/approve/run/verify, requeue | `docs/PHASE5.md` |
| 6 | HTTP exchanges, Traffic Inspector, encrypted evidence, restart recovery | `docs/PHASE6.md` |
| 7 | Postgres, Docker Compose, CI, this report | `docs/POSTGRES.md`, `.github/workflows/ci.yml` |

## 3. Release work in this phase

### Postgres

- `psycopg[binary]==3.2.3` is pinned in `backend/requirements.txt`.
- `artex/db.py` builds a real pool for Postgres (`pool_size`, `max_overflow`,
  `pool_recycle`, `pool_pre_ping`, `pool_timeout`).
- `artex/migrate.py` runs `alembic upgrade head`; the API calls it at startup
  when `ARTEX_RUN_MIGRATIONS=1`, which compose sets.
- `create_all` runs only for SQLite outside production. A Postgres database is
  built by the chain `0001_baseline` → `0006_phase6_traffic`: six revisions,
  25 tables.
- The suite runs unchanged on both backends; `ARTEX_TEST_DATABASE_URL` selects
  Postgres and the session fixture drops the schema then rebuilds it with the
  Alembic chain.

Two real defects were found only by running the suite on Postgres; both are
fixed on this branch:

1. Five ORM columns were declared `Integer` while the migrations create
   `BOOLEAN` (`jobs.cancel_requested`, `http_exchanges.request_body_capped`,
   `request_body_omitted`, `response_body_capped`, `response_body_omitted`).
   Postgres rejected every insert with a type mismatch on the boolean columns.
   They are now `Boolean`, which is right on both backends: SQLite stores 0/1 and
   the ORM returns `True`/`False` on both.
2. `test_phase6.py` read stored bytes with the `sqlite3` module and could not run
   on Postgres. It now reads through SQLAlchemy.

### Docker Compose

- `backend/Dockerfile`: python:3.12-slim, non-root `artex` (uid 10001),
  healthcheck, migrations at startup.
- `web/Dockerfile`: three stages (deps → build → runner), Next.js standalone
  output, non-root `node`, healthcheck, only the app port open.
- `infra/docker-compose.yml`: Postgres with a `pg_isready` healthcheck; API waits
  for `service_healthy`; web waits for the API; named volume `artex_pg`; only the
  web port is published.
- The evidence key and database password come from the environment through
  `${ARTEX_EVIDENCE_KEY:?…}` and `${POSTGRES_PASSWORD:?…}`, so compose stops with
  an error when either is missing. Neither value is in an image or the repo.
- **Docker is not available in this build environment** (no binary, no root, no
  user-namespace range). The compose file was parsed and checked: three services,
  `api` waits for a healthy `postgres`, `web` waits for a healthy `api`, only web
  publishes a port, volume `artex_pg` present. The images were not built and the
  stack was not started here. See section 7.

### CI

`.github/workflows/ci.yml` has five jobs:

| Job | Steps |
| --- | --- |
| `pytest (SQLite)` | python 3.12, pip cache on `requirements.txt`, `pytest -q` |
| `pytest (Postgres)` | same plus a `postgres:16` service with a health check |
| `e2e` | `python scripts/e2e_phase3.py` |
| `web` | node 22, `npm install`, `npx tsc --noEmit`, `npm run build` |
| `compose file` | `docker compose -f infra/docker-compose.yml config --quiet`, throwaway values |

Triggers: `push` and `pull_request`. A failing step fails the job.

**There is no `web/package-lock.json` on this branch**, so CI and the web image
use `npm install`, not `npm ci`, and npm versions are not pinned. That is a
known gap: `^` ranges resolve at build time. The pip side is pinned.

## 4. Security model

- Authorization first: out-of-scope targets refused before a probe and again at
  execution.
- AI proposes, code decides: scope, approval, budgets and writes are Python.
- Approval: a plan needs operator approval; the verifier needs stored evidence.
- Write gate: controlled writes only in approved, isolated, non-production
  environments, with a write ledger.
- Redaction before storage: headers, cookies, provider keys, credential pairs,
  JWTs, emails and card numbers are masked before capping and encryption.
- Encryption at rest: AES-GCM envelopes; production refuses to start without a
  key; rotation re-encrypts every row and reports unreadable rows.
- Sessions: server-side identity, throttled logins, reads need an account, writes
  need the operator role.
- Audit: authorization, refusal, runs, verification, decrypt failures and
  interrupted jobs are recorded.
