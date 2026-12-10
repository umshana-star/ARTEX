# ARTEX TRINITY — Build Plan

This plan turns the current FastAPI backend into the 10-section browser product
described in the brief. It follows `docs/AUDIT.md` and keeps every existing
control. No phase replaces the backend; each phase adds a thin product API and
a Next.js client over the modules that already work.

## 1. Guiding decisions

1. **Keep FastAPI as the only backend.** No Go service, no rewrite. New routes
   live in `backend/artex/api/` and reuse `authorization`, `auth`, engines and
   evidence.
2. **Close the authorization holes before the UI ships.** Assessment
   creation/authorization and discovery become operator-gated. `approved_by`
   comes from the session, never from the body. This is Phase 2 work because
   every screen depends on trustworthy records.
3. **The frontend never talks to the API cross-origin.** Next.js proxies
   `/api/artex/*` to FastAPI. Cookies stay `HttpOnly` on the web origin. No
   wildcard CORS. No token in `localStorage`.
4. **Every number comes from an endpoint.** No client-side invented stats and
   no seed data. Empty, loading, error and offline states are part of each
   screen's definition of done.
5. **Additive database changes only.** One Alembic revision per phase group,
   with upgrade + downgrade tests. Existing tables and APIs keep working.
6. **Secrets never reach the browser.** Settings endpoints return provider
   names, env-var names and "configured" booleans only. Saving a key writes to
   the process environment/secret file, never to the database in plaintext.
7. **Honesty in evidence.** Keep the `origin` (real_target vs fixture) and the
   seven-class taxonomy. Verification is a stored state with reasons, not a
   badge the UI invents.

### Frontend stack

Next.js 15 (App Router) + React 19 + TypeScript; Tailwind CSS 4 with design
tokens in CSS variables; `lucide-react` icons; TanStack Query for data states;
custom SVG primitives for charts (no chart library, full styling control);
Playwright for a small end-to-end smoke set. These are new dependencies because
the project has no frontend yet; nothing in the backend changes because of them.

### Design system (Phase A)

- Tokens: graphite `#0B0D10` / `#12161C` surfaces, hairline borders
  `rgba(255,255,255,.07)`, electric blue `#3B82F6`, violet `#8B5CF6`, severity
  colours, status colours (ok/warn/danger/offline).
- Type: Inter (UI) + JetBrains Mono (evidence, IDs, URLs), a clear 12/14/16/20/
  28/40 scale.
- Components: `AppShell` (sidebar, topbar, breadcrumb, connection pill),
  `Card`, `StatTile`, `DataTable` (sort, filter, paginate, empty state),
  `SeverityBadge`, `StatusPill`, `ConfidenceBadge`, `Timeline`, `Drawer`,
  `Toolbar`, `SearchInput`, `EmptyState`, `ErrorState`, `Skeleton`,
  `ScopeBanner`, `ConfirmDialog`, `Toast`.
- Motion: 150–220 ms transitions; no neon glow; graph edges animate only while
  a job is running.

## 2. How FastAPI serves the new Next.js frontend

### Development

- API: `uvicorn artex.main:app --reload --port 8000`.
- Web: `npm run dev` on `http://localhost:3000`.
- `next.config.ts` rewrites `/api/artex/:path*` to
  `${ARTEX_API_URL:-http://127.0.0.1:8000}/:path*`.
- Browser calls only `http://localhost:3000/api/artex/...`. The proxy forwards
  `Cookie` and returns `Set-Cookie`, so the session cookie belongs to the web
  origin.

### Production

- `web` runs `next build` with `output: "standalone"` and `next start` (or the
  standalone `server.js`) on port 3000.
- `ARTEX_API_URL=http://api:8000` inside the Compose network.
- Optional reverse proxy (Caddy/nginx) terminates TLS and forwards `/` to web;
  web proxies `/api/artex` to api. Only the proxy is exposed publicly.
- Uvicorn workers: 1 with SQLite; 2+ only with Postgres.

### Auth flow

1. `POST /api/artex/operator/login` → proxy → FastAPI `POST /operator/login`.
2. FastAPI sets `artex_op_session` (`HttpOnly`, `SameSite=Strict`, `Path=/`)
   and returns a bearer token in the body. A Next.js route handler **drops the
   token from the response body**; only the cookie survives.
3. Every later request carries the cookie; the proxy forwards it. Server
   components fetch with `cookies()` and `cache: "no-store"`.
4. `GET /operator/me` drives the shell's signed-in state. `401` redirects to
   `/login`; `403` renders a "not an operator" screen.
5. `POST /api/artex/operator/logout` revokes the server-side session and clears
   the cookie.
6. Mutating proxy routes check `Origin`/`Host` against the configured web
   origin as defence in depth.

## 3. Phases

Each phase ends with: backend tests green, `tsc --noEmit`, `next build`, and a
manual click-through of the screens it adds. No phase is "done" on a build
alone.

### Phase 1 — Audit and plan (this phase)

- **Files:** `docs/AUDIT.md`, `docs/TRINITY_PLAN.md`.
- **Endpoints:** none.
- **Test:** `cd backend && pytest -q` → 211 passed (recorded in AUDIT.md).
- **Done:** docs committed on `trinity/phase-1-audit`.

### Phase 2 — Security binding and product API foundation

Goal: a trustworthy API surface for the UI, with no new authorization holes.

- **Backend files:**
  - `artex/api/assessments.py` — require operator for create/authorize;
    `approved_by` = `operator:<username>` and `operator_id`; write an audit row.
  - `artex/api/discovery.py` — require operator to start a job; write actor.
  - `artex/api/ai.py` — require an authenticated account for `/ai/compare`.
  - `artex/api/product.py` (new) — read models for the shell.
  - `artex/api/settings.py` (new, Phase 6 grows it) — read-only effective config.
  - `artex/auth/service.py` — add login attempt throttling (per username+IP,
    in-process with lock, documented limit).
  - `artex/models.py` + `migrations/versions/0003_product.py` — `TaskRun`,
    `Worker`, `ReportRecord`, `SettingAudit`, plus `Finding.verification_status`,
    `Finding.evidence_level`, `Finding.verified_at`.
  - `artex/schemas.py` — paginated list envelopes with `total`, `items`.
- **New endpoints:**
  - `GET /ui/overview` — counts + severity split + latest activity + health.
  - `GET /findings?assessment_id&severity&status&q&limit&offset`
  - `GET /findings/{id}` — detail + evidence + retest history.
  - `GET /assets?assessment_id&kind&q&limit&offset`
  - `GET /assets/graph?assessment_id` — nodes/edges from stored discovery assets.
  - `GET /audit?assessment_id&action&limit&offset`
  - `GET /reports` (list) and `GET /reports/{id}`.
  - All operator-gated; all read-only.
- **Frontend files:** `web/` scaffold, `web/app/layout.tsx`, `(auth)/login`,
  `(app)/layout.tsx`, `components/shell/*`, `lib/api.ts`, `lib/auth.ts`,
  `lib/types.ts`, `app/globals.css`, `next.config.ts`.
- **Test:** pytest additions (~15) for auth binding, filters, pagination,
  empty DB; Playwright: login, shell renders, 401 redirect, logout.

### Phase 3 — Design system, shell, Overview, Targets & Assets

- **Files:** `web/components/ui/*` (all primitives), `web/app/(app)/page.tsx`
  (Overview), `web/app/(app)/assets/page.tsx`, `assets/[id]/page.tsx`,
  `components/assets/AssetGraph.tsx`, `components/charts/*`,
  `components/overview/*`.
- **Endpoints:** from Phase 2; add `GET /assessments/{id}/scope` summary if the
  assessment detail is not enough. No new writes.
- **Overview content:** active/completed tasks (TaskRun + DiscoveryJob),
  authorized targets, discovered assets, verified findings, findings by
  severity, running workers, recent activity (audit), latest reports, system
  health (`/health` + `/ops/preflight` status shown as "last checked", never
  auto-run).
- **Assets:** searchable table (server-side `q`), kind/confidence/scope
  filters, coverage (in-scope vs discovered), graph with pan/zoom, node click
  drawer, "not authorized" styling for out-of-scope hosts, link to findings.
  Dual graph: discovery asset graph + black-box host graph once Phase 5 stores
  it; until then only real stored assets are shown.
- **Test:** pytest (asset graph shape, filters); `tsc`; `build`; Playwright
  against a database populated through the API (no hardcoded fixtures in the
  UI); screenshots reviewed at 1440 and 1024 px.

### Phase 4 — Trinity AI, Operations, Agents

- **Backend files:**
  - `artex/trinity/planner.py`, `workers.py`, `verifier.py`, `memory.py`,
    `budget.py` (new package).
  - `artex/api/trinity.py` — objectives, plans, approvals, tasks, worker runs.
  - `artex/api/operations.py` — unified operations list (discovery, black-box,
    access-control, orchestrate, validation).
  - `artex/engines/orchestrator.py` — persist `TaskRun`/steps instead of
    returning an ephemeral run; keep the deterministic gate as final authority.
  - `artex/ai/router.py` + `ai/usage.py` — persist `ModelCall` for every call;
    make budget windows database-backed so restarts and multiple workers share
    the cap.
  - Migration `0004_trinity.py`: `Objective`, `Intent`, `TrinityTask`,
    `TaskMemory`, `WorkerRun`, `Approval`.
- **Rules (enforced in code, not prompt-only):**
  - Planner may read scope and history; it cannot approve or execute.
  - Workers execute only tasks whose intents map to an existing `authorize()`
    allow decision; every run records tool, target, decision, tokens, cost.
  - Verification requires ≥2 independent evidence items and a non-AI
    deterministic signal; otherwise status stays `unverified` with reasons.
  - Task memory is explicit, scoped per assessment, and never silently reused
    across targets.
  - Concurrency and token/task budgets are read from settings and enforced
    before each step; a breach stops the run with a recorded reason.
- **New endpoints:** `GET/POST /objectives`, `POST /objectives/{id}/plan`,
  `POST /plans/{id}/approve`, `GET /tasks`, `GET /tasks/{id}`,
  `GET /workers`, `POST /workers/{id}/pause|resume` (only if a worker
  supervisor exists; otherwise omit), `GET /operations`, `GET /models/usage`.
- **Frontend files:** `app/(app)/trinity/page.tsx`, `trinity/[taskId]`,
  `app/(app)/operations/page.tsx`, `app/(app)/agents/page.tsx`,
  `components/trinity/*` (intent list, plan approval, task timeline, token
  meter), `components/agents/WorkerGrid.tsx`.
- **Test:** unit tests for planner scope rejection, duplicate-intent
  suppression, budget stop, approval-required execution, verifier refusing
  thin evidence; API tests; Playwright plan→approve→run→review with a local
  synthetic target (no external calls).

### Phase 5 — Findings, Evidence & Traffic Inspector

- **Backend files:**
  - `artex/models.py` + migration `0005_evidence.py`: `HttpExchange`
    (method, url, request/response headers redacted, status, sizes, timing,
    sha256, finding_id, job_id, assessment_id, encrypted flag), `Retest`.
  - `artex/engines/blackbox/*` — persist pages/endpoints/hosts/graph and the
    observed exchanges through the redaction layer instead of returning only a
    dict.
  - `artex/api/traffic.py` — list/detail with search and filters; payload
    viewer-safe (redacted, size-capped).
  - `artex/api/findings.py` — verification transitions create a reason + actor
    + evidence links; retest create/run/list (reuses gated validators).
  - `artex/evidence/redaction.py` — one redaction path for storage and display.
- **Encryption decision:** the code today has redaction, not at-rest
  encryption. Phase 5 adds field-level encryption for response bodies with a
  key from `ARTEX_EVIDENCE_KEY` (AES-GCM via `cryptography`), keeps hashes, and
  documents key rotation. If the operator prefers full-disk encryption only,
  that is a settings choice; the default is field-level.
- **New endpoints:** `GET /traffic`, `GET /traffic/{id}`,
  `GET /findings/{id}/evidence`, `POST /findings/{id}/verify`,
  `POST /findings/{id}/retest`, `GET /findings/{id}/retests`.
- **Frontend files:** `app/(app)/findings/page.tsx`, `findings/[id]`,
  `app/(app)/traffic/page.tsx`, `traffic/[id]`, `components/traffic/*`
  (request list, header/body tabs, raw/pretty toggle, copy-safe),
  `components/findings/*`.
- **Test:** redaction-before-storage tests, encryption round-trip, API filter
  tests, UI empty/denied states; Playwright: open a finding, follow evidence to
  the traffic row, run a verification that is refused for thin evidence.

### Phase 6 — Reports & Settings

- **Backend files:**
  - `artex/reports/builder.py` — executive summary, scope, methodology,
    findings (severity distribution, evidence, affected assets, remediation,
    retest status), provenance notice; persists `ReportRecord` (JSON snapshot).
  - `artex/api/reports.py` — list, detail, `GET /reports/{id}.json`,
    `GET /reports/{id}.html`; PDF through a print-optimised HTML route (browser
    print-to-PDF), documented as the practical path.
  - `artex/api/settings.py` — read/validate/write provider profiles (OpenAI-
    compatible, Anthropic, Ollama), LLM routing profiles, worker concurrency,
    token/task budgets, approval policy, scope defaults, noise profiles, MCP
    integrations; validation endpoint returns field errors without saving.
  - `artex/secrets.py` — write keys to a `0600` env file or Docker secret;
    return only names + `configured: true`.
  - Migration `0006_reports_settings.py`.
- **New endpoints:** `GET/POST /reports`, `GET /reports/{id}`,
  `GET /reports/{id}/json`, `GET /reports/{id}/html`,
  `GET /settings`, `POST /settings/validate`, `PUT /settings`,
  `GET /providers`, `POST /providers/test` (bounded, no target contact).
- **Frontend files:** `app/(app)/reports/page.tsx`, `reports/[id]`,
  `app/(app)/settings/page.tsx` (+ tabs: Providers, Models, Workers, Budgets,
  Approvals, Scope, Noise, MCP), `components/reports/*`,
  `components/settings/*` with client-side validation plus server errors.
- **Test:** report snapshot content matches DB; no key material in any
  response (assert recursive scan); settings validation cases; Playwright:
  edit a budget, get a validation error, save, reopen and see persisted value,
  export JSON.

### Phase 7 — Docker Compose and clean-install test

- **Files:** `backend/Dockerfile`, `web/Dockerfile`, `web/.dockerignore`,
  `docker-compose.yml` (root), `.env.example` (root), `infra/nginx.conf`
  (optional TLS proxy), `Makefile` or `scripts/up.sh`, root `.gitignore`,
  `docs/DEPLOYMENT.md` update.
- **Services:** `api` (FastAPI, alembic upgrade on entrypoint, healthcheck),
  `web` (Next standalone, depends_on api healthy), `postgres` (pgvector),
  `redis` (only when a real consumer exists; otherwise leave it out),
  optional `proxy`.
- **Test:** from a clean checkout and empty volumes:
  `docker compose up --build` → healthcheck green → login with bootstrap
  operator → create assessment, add target, authorize → overview shows real
  zeros with empty states → export a JSON report. Record the transcript.
  Then upgrade an existing volume from the previous schema and confirm data
  survives.
- **Also:** add `psycopg[binary]` to requirements, a `.gitignore`, and a CI
  workflow running pytest, `tsc`, and `next build`.

### Phase 8 — Final verification and report

- Full pytest suite (all phases), `tsc --noEmit`, `next build`, Playwright
  suite against Compose.
- Security checklist: unauthenticated calls rejected, role checks, scope
  denial paths, approval gates, audit rows for every mutation, no secret in
  responses/logs, budget stop, evidence redaction/encryption.
- Accessibility and visual pass: keyboard navigation, focus states, contrast,
  empty/error/offline states, 1440/1024/390 px.
- `docs/TRINITY_REPORT.md`: what was built, exact commands and outputs, what
  was not verified, known limits.

## 4. Endpoint ownership summary

| Area | Existing | New |
|---|---|---|
| Auth | login, logout, me | login throttling |
| Assessments | list/get/create/authorize/scope-check | operator binding, scope summary |
| Discovery | start/list/get/assets/findings/analyze | operations view |
| Black-box | POST blackbox, preflight | persisted runs + graph |
| Access control | analyze, orchestrate, reports | persisted runs, filters |
| Product reads | — | overview, findings, assets, graph, audit, reports |
| Trinity | — | objectives, plans, approvals, tasks, memory, usage |
| Traffic | — | exchanges, detail |
| Settings | — | providers, profiles, budgets, policies, MCP |

## 5. Testing policy per phase

- Backend logic change → focused pytest file plus the full suite at phase end.
- Any new route → tests for 401, 403, validation error, empty result, success.
- Any UI screen → `tsc --noEmit`, `next build`, and a Playwright check of the
  screen's primary action against a real API.
- No screenshot or manual claim counts as a test of behavior; the report will
  say what was run and what was only built.
- End-to-end runs use only local synthetic targets and `origin="fixture"`.
  No external target is contacted without the operator's explicit approval and
  a passing preflight.

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Long synchronous endpoints block the UI (discovery/orchestrate) | Phase 4 moves runs to persisted tasks with polling; keep request-triggered start, never fake progress |
| SQLite write contention with concurrent workers | Keep 1 uvicorn worker for SQLite; Compose default uses Postgres; document limits |
| Evidence volume grows fast | Size caps + redaction + retention setting; paginate everything |
| Secret leakage in new Settings API | Env-ref indirection, write-only secret fields, recursive no-secret assertion test |
| UI drifts into fake states | Every tile/table bound to typed API data; empty states required; Playwright asserts zero/empty rendering |
| Breaking existing APIs | Additive routes only; existing tests must stay green after every phase |

## 7. Out of scope (unless the operator asks later)

- Go services, microservices, message brokers.
- Automated source patching (recommendations + regression scaffolds stay).
- Stealth, persistence, credential theft, lateral movement, uncontrolled
  exploitation — excluded by the platform's safety model.
- Multi-tenant accounts and SSO; the single-operator model stays.
