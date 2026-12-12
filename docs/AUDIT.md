# ARTEX — Phase 1 Audit (TRINITY baseline)

Audit date: 2026-12-10. Auditor: Buffy (coding agent).
Repository: `umshana-star/ARTEX` (fork of `Monty0206/ARTEX`), branch `main`,
commit `cb4b437` ("Stage 3 recovery: environment preflight for direct-egress
(SSRF controls unchanged)").

Scope of this document: the code and tests that exist **today**. It does not
describe the target product as if it were built. The target product is covered
separately in `docs/TRINITY_PLAN.md`.

> **Note (Phase 2):** sections 1–9 describe the code **before** Phase 2. Section
> 10 lists the findings that are now fixed and the ones that stay open.

## 1. Method and evidence

Commands run in `/workspace/chats/ebcc9d2bb3a8019d4b4da177/backend` on
Python 3.12.3:

```
pip install -r requirements.txt        # exit 0
pytest -q                              # 211 passed in 38.04s
pytest --collect-only -q               # 211 tests collected
```

Exact result line:

```
...................................................................      [100%]
211 passed in 38.04s
```

The README and `docs/CHECKLIST.md` state "197 tests pass". That number is
out of date; the real count is **211**. No test failed and no test errored.

No application code was changed in this phase.

## 2. What the repository really is

- **One Python service**: `backend/artex`, FastAPI 0.115.5, SQLAlchemy 2.0,
  Pydantic 2, SQLite by default, Alembic for production schema management.
- **No Go backend.** The repository contains no Go module, no `*.go` file and
  no Go service. Any brief that mentions a Go backend is wrong.
- **No frontend.** There is no `package.json`, no `next.config`, no `src/`
  frontend tree, no build pipeline for a UI. The only user-facing report is a
  self-contained HTML string rendered by `engines/accesscontrol/report.py`.
- **No background worker/queue.** `redis_url` exists in settings but nothing
  imports or uses Redis. Discovery, black-box discovery and orchestration all
  run **inside the HTTP request** (synchronous route functions).
- **No Docker image for the application.** `infra/docker-compose.yml` starts
  only Postgres (pgvector) and Redis for local development. There is no
  backend Dockerfile and no web Dockerfile.

Tree (110 files, about 11.5k lines of Python including tests):

```
README.md
backend/
  artex/
    main.py, config.py, db.py, models.py, schemas.py, authorization.py, audit.py
    auth/            service.py, deps.py
    api/             assessments, ai, discovery, operator, accesscontrol, blackbox
    ai/              asri, prompts, providers, registry, router, usage
    engines/
      base.py, orchestrator.py, preflight.py, public_surface.py
      discovery/     engine, probes
      accesscontrol/ engine, checks, verifier, exposure, report, static_analyzer,
                     models, frameworks/{base, python_parser, express_js, golang}
      validation/    service.py
      blackbox/      client, engine, extract, fingerprint, graph, hosts, multi,
                     personas, compare, report
    evidence/redaction.py
  migrations/        env.py, versions/0001_baseline.py, 0002_phase5.py
  tests/             23 files, 211 tests
  requirements.txt, pytest.ini, alembic.ini, .env.example
docs/                14 documents incl. adr/ADR-0009
infra/               docker-compose.yml, modal/
```

## 3. Module boundaries as they exist

| Module | Real responsibility | State |
|---|---|---|
| `artex.authorization` | Deterministic gate: authorization record validity, scope match (domain/ip/cidr), intensity ordering, deny-by-default, controlled-write extension (ADR-0009) | Complete, well tested (22 tests) |
| `artex.auth` | One operator account, PBKDF2 passwords, server-side sessions (SHA-256 token hash), `current_account` / `require_operator`, fail-closed | Complete for one account; no lockout/rate limit |
| `artex.api.assessments` | Create/list/get assessment, attach authorization, scope-check | Works, **unauthenticated** |
| `artex.api.operator` | Login/logout/me; test environments; test resources; controlled-write grant/confirm | Works, operator-gated, audited |
| `artex.api.discovery` | Start/list discovery jobs, job detail, assets, findings, ASRI analysis | Works, **unauthenticated** |
| `artex.api.ai` | Model/role status, ASRI cross-model compare | Works, **unauthenticated** |
| `artex.api.accesscontrol` | Source-tree analysis, 13-step orchestrator, JSON and HTML report | Works, operator-gated |
| `artex.api.blackbox` | URL-based discovery, multi-persona discovery, `/ops/preflight` | Works, operator-gated |
| `artex.engines.discovery` | DNS, ports, HTTP fingerprint, TLS, API docs, sensitive files, live + synthetic probe backends | Working engine, 11 tests |
| `artex.engines.accesscontrol` | Python AST analyzer, deterministic checks, exposure paths, runtime persona verifier, live SSRF-hardened HTTP backend | Working, heavily tested |
| `artex.engines.blackbox` | Crawl, JS/API extraction, OpenAPI, GraphQL detect, fingerprints, host inventory, personas | Working; **results are not persisted** |
| `artex.engines.validation` | Controlled-write service, ledger, redacted HTTP evidence | Working (37 tests with the gate) |
| `artex.engines.orchestrator` | Chains discovery → source analysis → prioritisation → proposal → report | Working, 7 tests; run is not stored |
| `artex.ai` | Registry, router, providers (offline/Claude/Modal/OpenAI-compatible), ASRI compare, prompts | Working; `ModelCall` rows are never written |
| `artex.audit` | Append-only `AuditEvent` writes | Works; no read API |
| `artex.engines.base` + `public_surface.py` | Generic Engine ABC and a placeholder Engine A | **Dead/duplicate** (see §5) |

Naming mismatch worth knowing: the docs describe "engines A–H", but only
discovery, access-control, validation, black-box and the orchestrator exist.
`private_api`, `entrypoint`, `vulnerability`, `remediation` and `retest`
engines have no files. `public_surface.py` is a placeholder that predates the
real discovery engine.

## 4. What works and is tested

| Area | Evidence |
|---|---|
| Deterministic authorization, scope, expiry, intensity, controlled writes | `test_authorization.py` (22), `test_controlled_validation.py` (37) |
| Operator auth: login, sessions, revocation, expiry, spoof rejection, audit | `test_operator_auth.py` (13) |
| Discovery engine over synthetic backend, gate denial, assets/findings | `test_discovery.py` (11) |
| Access-control AST checks, corrections, runtime verification, report | 7 + 13 + 6 tests |
| SSRF defenses and HTTPS IP pinning | `test_live_backend_ssrf.py` (16), `test_live_backend_https_pin.py` (6) |
| Black-box discovery, cross-host, personas, readiness | 7 + 6 + 8 + 6 tests |
| Orchestrator (approval gates, origin labelling) | `test_orchestrator.py` (7) |
| Multi-framework parsers | `test_frameworks.py` (5) |
| Preflight direct-egress check | `test_preflight.py` (8) |
| Redaction | `test_redaction.py` (9) |
| Model registry / routing | `test_registry.py` (10), `test_asri.py` (6) |
| Migrations: clean install, upgrade with data, downgrade | `test_migrations.py` (3) |
| API smoke tests | `test_api.py` (5) |

Migrations are real and consistent with the ORM: `test_clean_install_creates_full_schema`
asserts that every `Base.metadata` table exists after `alembic upgrade head`,
and it passes. `0002_phase5` is additive with batch mode for SQLite, and the
downgrade test passes.

Useful data model today: `Assessment`, `Authorization`, `Target`, `Asset`,
`Finding`, `Evidence`, `DiscoveryJob`, `TestEnvironment`, `TestResource`,
`WriteLedger`, `OperatorAccount`, `OperatorSession`, `ModelCall`, `AuditEvent`.

## 5. Incomplete, broken, duplicated or dead

1. **`engines/public_surface.py` is dead code.** It is a Phase-2 placeholder
   that creates an `info` finding "Public host observed". Nothing imports it;
   the real engine is `engines/discovery/engine.py`. It duplicates the concept
   and would mislead a reader.
2. **`ModelCall` is never persisted.** The table exists and the docs promise
   per-call usage/cost dashboards, but no code constructs a `ModelCall`.
   `BudgetGuard` keeps spend in process memory, so a restart resets monthly
   spend. Any AI usage or cost screen would show fabricated data unless this is
   fixed first.
3. **Black-box results are not stored.** `POST /assessments/{id}/blackbox`
   returns a report object and writes one audit row. Pages, endpoints, hosts,
   graphs and observed HTTP exchanges do not reach the database. There is
   nothing to list later and no job/run record.
4. **No HTTP exchange store for a Traffic Inspector.** Evidence of kind
   `http_exchange` is written only by the controlled-validation service and the
   access-control runtime verifier. Black-box traffic is explicitly
   "in-memory only; never persisted raw" (`blackbox/client.py`). There is also
   no API to list evidence at all.
5. **No verification-status model.** `Finding` has `confidence`
   (discovered/reachable/exposed/verified/unknown) and `engine`, but no
   `verification_status`, `evidence_level`, `retest_history` or discovery
   timestamp beyond `created_at`. Phase 6 computes a seven-class taxonomy at
   report time but does not store it on the finding.
6. **No retest records.** `docs/CHECKLIST.md` marks retesting as not started.
   There is no retest table, endpoint or engine.
7. **Orchestrator runs are ephemeral.** `orchestrate` returns `run_id` but no
   row is written; the frontend could not list or reopen a run.
8. **No aggregate/statistics endpoints.** Counts must be computed by fetching
   full lists. Several lists are unpaginated and unfiltered.
9. **Untested production path:** `requirements.txt` has no PostgreSQL driver
   (`psycopg`), yet `docs/DEPLOYMENT.md` and `DATABASE_URL` examples use
   `postgresql+psycopg`. A Postgres deployment would fail at engine creation.
10. **No `.gitignore`.** The repository has none; a local `backend/.venv`,
    `artex.db` or `__pycache__` is untracked but easy to commit by accident.
11. **Redis is configured but unused.** `ARTEX_REDIS_URL` and the compose
    service exist with no consumer.
12. **Docs drift.** README/CHECKLIST say 197 tests; the real count is 211.
    `docs/ARCHITECTURE.md` shows a Next.js client, Postgres+pgvector and Redis
    as if present, and lists engines that do not exist. `DECISIONS.md` marks
    ADR-0009 "PROPOSED, no code written", but the gate is implemented and
    tested. `SECURITY.md` mentions `ctl`-style controls that exist only for the
    endpoints listed there.
13. **No CI.** No workflow, no lint config, no type checking.

Nothing found is a *blocking* test failure. The suite is green.

## 6. HTTP endpoints today (28 routes)

Auth legend: **public** = no session needed; **any account** = `current_account`;
**operator** = `require_operator` (authenticated + `is_operator`).

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health` | public | version/status |
| POST | `/assessments` | public | create draft + targets |
| GET | `/assessments` | public | list all, no paging |
| GET | `/assessments/{id}` | public | detail |
| POST | `/assessments/{id}/authorize` | public | `approved_by` accepted **from the client** |
| POST | `/assessments/{id}/scope-check` | public | deterministic gate, audited |
| GET | `/ai/models` | public | registry + role status + budget numbers |
| POST | `/ai/compare` | public | ASRI comparison over a hypothesis |
| POST | `/assessments/{id}/discovery` | public | **runs live probes** |
| GET | `/assessments/{id}/discovery` | public | job list |
| GET | `/discovery/{job_id}` | public | job detail |
| GET | `/discovery/{job_id}/assets` | public | assets |
| GET | `/discovery/{job_id}/findings` | public | findings + evidence |
| POST | `/discovery/{job_id}/analyze` | public | writes ASRI evidence |
| POST | `/operator/login` | public | credential exchange, sets cookie |
| POST | `/operator/logout` | any account | revokes token |
| GET | `/operator/me` | any account | identity |
| POST | `/assessments/{id}/test-environments` | operator | audited |
| POST | `/test-environments/{id}/approve` | operator | audited |
| POST | `/assessments/{id}/test-resources` | operator | audited |
| POST | `/assessments/{id}/controlled-writes/grant` | operator | audited |
| POST | `/assessments/{id}/controlled-writes/confirm` | operator | audited |
| POST | `/assessments/{id}/access-control/analyze` | operator | source-root path |
| POST | `/assessments/{id}/orchestrate` | operator | runs synchronously |
| GET | `/assessments/{id}/access-control/report` | operator | JSON |
| GET | `/assessments/{id}/access-control/report.html` | operator | HTML |
| GET | `/ops/preflight` | operator | neutral control hosts only |
| POST | `/assessments/{id}/blackbox` | operator | URL discovery |

There is **no** endpoint for: findings list, asset list, audit list, reports
list, settings, model profiles, worker status, tasks/operations list, traffic
requests, or dashboard statistics.

## 7. Data available for each TRINITY section

| # | Section | Backend data today | Verdict |
|---|---|---|---|
| 1 | Overview | assessments, jobs, assets, findings, audit events; ModelCall empty; reports computed on demand | **Partial** — no stats endpoint, no worker concept |
| 2 | Targets & Assets | targets, assets, scope-check, discovery assets; black-box host inventory is returned but not stored | **Partial** — no asset list endpoint, no stored graph for black-box |
| 3 | Trinity AI | ASRI compare + model/role status; no planner, worker or verifier agents, no task memory | **Mostly missing** |
| 4 | Operations | discovery jobs, orchestrate (ephemeral), preflight | **Partial** — jobs only, no unified operations record |
| 5 | Agents | none | **Missing** |
| 6 | Findings | findings + evidence, severity, confidence; no verification status, evidence level, retest | **Partial** |
| 7 | Traffic Inspector | `http_exchange` evidence from validation/runtime; no API, no black-box traffic, no at-rest encryption | **Mostly missing** |
| 8 | Reports | access-control JSON + HTML; no executive summary section, no PDF, no list, no retest status | **Partial** |
| 9 | Activity & Audit | `audit_events` written for gate decisions and operator actions | **Data exists, no API** |
| 10 | Settings | env vars + JSON model registry file; no API, no validation endpoint | **Missing (API)** |

## 8. Security gaps

Ordered by risk to the target product.

1. **Unauthenticated state-changing and network-touching endpoints.**
   `POST /assessments/{id}/discovery` performs real DNS/TCP/HTTP probes against
   the assessment scope with no session. Any caller who can reach the API can
   start one (after a public `/authorize` call). `POST /ai/compare` can spend
   model budget. This contradicts the "operator-gated" posture documented
   elsewhere.
2. **Client-supplied authorization identity.** `POST /assessments/{id}/authorize`
   takes `approved_by` from the request body. There is no linkage to the
   authenticated operator, no signature, no audit row. A self-declared
   authorization is not an authorization.
3. **No CSRF/origin defense beyond the cookie.** Sessions use
   `SameSite=strict` and `HttpOnly`, but there is no `Secure` flag (cookie set
   over HTTP in dev), no CSRF token and no origin check. A same-site proxy
   frontend is the safe integration path.
4. **No login rate limit or lockout.** `auth/service.py` has no attempt counter.
   PBKDF2 (240k iterations) helps offline guessing, not online guessing.
5. **CORS is not configured.** A browser frontend on another origin cannot call
   the API with credentials. The plan must use a same-origin proxy, not a
   permissive `allow_origins=["*"]`.
6. **No at-rest encryption of evidence.** Redaction is implemented
   (`evidence/redaction.py`), but SQLite/SQLAlchemy stores evidence as plaintext.
   The brief's "keep the existing encryption" does not match the code: there is
   redaction, not encryption.
7. **Secrets handling is partly good.** Provider credentials are referenced by
   env-var *name*; `ModelSpec.to_status()` returns only `credential_configured`
   and the env-var name. No endpoint returns key values. Keep this rule when
   adding Settings.
8. **Prompt-injection protection is thin.** Role prompts set an
   authorized-security frame, but retrieved target content is passed into
   compare/analysis without explicit delimiting, provenance labels or an
   instruction to ignore embedded instructions. AI output cannot execute
   actions (good), but it can mislead an operator.
9. **Budgets are in-memory.** `BudgetGuard` is per-process; restart resets
   spend. Concurrent workers would not share a cap.
10. **No egress allowlist beyond the SSRF rules.** Discovery/black-box are
    scope-gated and SSRF-hardened; there is no OS-level worker isolation,
    container isolation or outbound firewall.
11. **No account management, MFA, session listing or password rotation API.**
    The single operator is seeded by env vars.

## 9. Gap between current code and the target product

The target product is a 10-section browser application on top of these
capabilities. The backend has strong assessment primitives but almost no
product API. Gaps:

- **Frontend:** 100% missing (no Next.js app, no design system, no auth UI).
- **Product API:** missing overview stats, findings/assets/audit/report lists,
  filters, pagination, settings, providers, workers, tasks.
- **Trinity AI roles:** missing planner/worker/verifier orchestration with task
  memory, budgets and approvals as first-class records.
- **Agent/worker model:** missing registry, concurrency, heartbeats, isolation.
- **Evidence and traffic:** missing persisted request/response records, a
  listing API and a viewer-safe payload shape.
- **Verification & retest:** missing stored verification status, evidence level,
  retest records and before/after comparison.
- **Reporting:** missing a report record, executive-summary data contract, JSON
  export endpoint and PDF path.
- **Operations:** assessment/scoping UX exists only as raw API calls; no
  authorization binding to the operator.
- **Settings:** no provider/profile/budget/approval/scope/noise/MCP model or API.
- **Deployment:** no application containers, no single clean-install path, no
  web server/proxy, no health orchestration.

The architecture is a good base. The plan in `docs/TRINITY_PLAN.md` keeps it and
adds a thin product API and a Next.js client without replacing working modules.

## 10. Phase 2 status update (2026-12-10)

This audit is a snapshot of the code before Phase 2. The following findings were
fixed in Phase 2 (branch `trinity/phase-2-foundation`):

- Ten open routes are now gated: assessment create/authorize, discovery start,
discovery analyze and `/ai/compare` are operator-only; assessment/asset/finding
reads and `/ai/models` need any authenticated account. Tests cover 401 and 403
per route (`backend/tests/test_security_gates.py`).
- `approved_by` is derived from the session; the request field is forbidden (422).
- Login throttling (429 + `Retry-After`) and a configurable CORS policy are in place.
- `engines/public_surface.py` (dead placeholder) was deleted.
- Redis was removed from config, `.env.example`, Compose and docs (nothing used it).
- A root `.gitignore` exists.
- The documentation now matches the code (architecture, migrations, ADR-0009
status, test counts).
- A Next.js app shell (`web/`) exists with login, the ten routed sections and a
same-origin API proxy. Sections show honest "not built yet" states.

Test evidence after Phase 2, from a fresh clone of this branch:

```
233 passed in 55.78s
```

Still open after Phase 2 (unchanged by this work): `ModelCall` persistence,
stored black-box runs and HTTP exchanges, verification/retest records, aggregate
endpoints, field-level evidence encryption, Postgres driver, CI, application
container images, and all section content.