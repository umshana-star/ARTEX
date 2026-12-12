# ARTEX — final report (Phase 7 release)

11 December 2026, branch `trinity/phase-7-release`. This report says what was
built, what was run, and the raw output; where a check could not run here, it
says so.

## 1. End to end

One operator signs in, creates an assessment, names targets, records an
authorization; every later action is bound to it.

- **Scope.** `artex.authorization` checks the target against the allowlist and the
  authorization before a probe and again at execution. No model can widen it.
- **Discovery.** DNS → ports → HTTP → TLS → API docs → sensitive files; each probe
  gated, rate-limited and recorded as evidence.
- **Source analysis.** AST pass: missing auth, BFLA, BOLA/IDOR, mass assignment,
  over-exposure, with file and line.
- **Reasoning.** Models propose priorities and intents; the operator approves;
  a worker runs only approved in-scope intents; a verifier confirms a finding only
  with stored evidence. Each step is a `job_steps` row.
- **Traffic.** Each outbound HTTP request is an `http_exchanges` row with redacted
  headers, capped redacted bodies, status and timing.
- **At rest.** AES-GCM envelopes keyed by `ARTEX_EVIDENCE_KEY` (missing key in
  production is a startup error, wrong key answers 409); reports as HTML and JSON;
  `AuditEvent` append-only.

## 2. Phase evidence

Phases 1–6 delivered the auth/scope core, ASRI (registry, router, offline
provider), discovery over an injectable probe backend, the product read API with
the ten-section web shell, findings/retests/reports/settings/usage, jobs, workers
and the plan/approve/run/verify loop, and HTTP exchanges with encrypted evidence
and restart recovery. Their documents are `AUDIT`, `DISCOVERY`, `PHASE5`,
`PHASE6` in `docs/`; the suite grew from 233 tests to today's 307.

## 3. Release work

**Postgres.** `psycopg[binary]==3.2.3` pinned; `artex/db.py` builds a pool
(`pool_size`, `max_overflow`, `pool_recycle`, `pool_pre_ping`); `artex/migrate.py`
runs `alembic upgrade head` at startup when `ARTEX_RUN_MIGRATIONS=1`. `create_all`
runs only for SQLite outside production; Postgres is built by `0001_baseline` →
`0006_phase6_traffic` (6 revisions, 25 tables). `ARTEX_TEST_DATABASE_URL` runs the
suite on Postgres. That run found two real defects, both fixed: five ORM columns
were `Integer` while the migrations create `BOOLEAN`, so inserts failed (now
`Boolean`); `test_phase6.py` read bytes with sqlite3 (now SQLAlchemy).

**Compose.** Backend: python:3.12-slim, non-root `artex` (10001), healthcheck,
migrations at start. Web: three stages, Next.js standalone, non-root `node`, only
the app port open. `api` waits for a healthy `postgres`, `web` for `api`, named
volume `artex_pg`, only the web port published. Key and password come from the
environment via `${…:?…}`, so compose stops without them.

**CI.** Five jobs: pytest on SQLite (pip cache), pytest on `postgres:16`, e2e,
web (`npm install`, `tsc --noEmit`, build), compose config check; on `push` and
`pull_request`, any failure fails the job. There is **no `web/package-lock.json`**,
so CI uses `npm install`, not `npm ci`; web versions are unpinned.

## 4. Security model

- Out-of-scope targets refused before a probe and at execution; AI proposes, code
  decides; budgets and writes are Python.
- A plan needs operator approval; the verifier needs stored evidence.
- Writes only in approved, isolated, non-production environments, with a ledger.
- Redaction before storage (headers, cookies, keys, JWTs, emails, card numbers),
  then AES-GCM at rest; rotation re-encrypts every row.
- Server-side sessions, throttled logins, reads need an account, writes need the
  operator role; refusals, runs, verification and decrypt failures are audited.

## 5. How to run it

From `infra/`: set the four variables the root README names, `docker compose up
--build -d`, open port 3000; the API migrates at start. Without containers:
`backend` venv, `pip install -r requirements.txt`, `pytest -q`, `uvicorn
artex.main:app --port 8000`; `web`: `npm install`, `npm run dev` with
`ARTEX_API_URL` set. By hand: set `ARTEX_DATABASE_URL`, `alembic upgrade head`.

## 6. Checks on a fresh clone

| Check | Result |
| --- | --- |
| `pytest -q` | `307 passed in 42.94s`, exit 0 |
| `pytest -q`, Postgres | `307 passed in 43.31s`, exit 0 |
| `scripts/e2e_phase3.py` | `E2E PASS — 93 checks`, exit 0 |
| `npx tsc --noEmit` | exit 0 |
| `npm run build` | exit 0; /traffic 7.51 kB, shared 103 kB |
| `alembic upgrade head`, empty Postgres | 6 revisions, head `0006_phase6_traffic`, 25 tables |
| uvicorn, `ARTEX_RUN_MIGRATIONS=1`, empty DB | health ok, 6 upgrades, 25 tables |
| Compose parse and field checks | 3 services, `api` waits for healthy `postgres`, `web` for `api`, only web publishes a port, volume `artex_pg` |
| Browser walk, 10 sections, 1440 and 360 | all 200, no page error, no overflow |

The walk covered Overview, Targets & Assets, Findings, Traffic Inspector, Trinity
AI, Operations, Agents, Reports, Activity & Audit and Settings, seeded SQLite,
offline provider, synthetic probe; no real host was contacted; it ran on this
branch's web code.

## 7. Not covered

- **Images not built, compose not started here:** no daemon, no root, no
  user-namespace range. The file was parsed and CI checks it; no `docker compose
  up` output exists. Largest gap.
- **CI has not run yet.**
- **No npm lockfile**, so `npm ci` is impossible.
- The queue is in-process; a restart marks runs failed rather than resuming.
- Capture covers HTTP probes only; a synchronous discovery leaves `run_id` empty.
- Redaction is pattern based; an unusual format can pass.
- Reports have no template editor, PDF export or scheduler.
- The AI layer ran offline and with stubs; no paid call.
- No external target was contacted and no load test was run.
- Postgres ran on one local instance (test-only `pgserver`): no failover,
  replication, database TLS, backup drill or old-release migration.
