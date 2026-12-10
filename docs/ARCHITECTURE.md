# ARTEX Architecture

This document describes the system as implemented. For the gap list against the
target TRINITY product, see `docs/AUDIT.md`. For the build order, see
`docs/TRINITY_PLAN.md`.

## Overview

```
┌────────────────────────────────────────────┐
│ Web app (Next.js 15, `web/`)               │
│ app shell · login · 10 routed sections     │
│ /api/artex proxy (same-origin, cookie)     │
└───────────────────┬────────────────────────┘
                    │ HTTP (server-side proxy)
┌───────────────────▼────────────────────────┐
│ FastAPI backend (`backend/artex`)          │
│ auth · assessments · operator · discovery  │
│ access-control · black-box · AI (ASRI)     │
└───────┬──────────────────────┬─────────────┘
        │                      │
┌───────▼────────────┐  ┌──────▼──────────────────┐
│ Deterministic core │  │ ASRI AI layer           │
│ authorization      │  │ registry · router ·     │
│ engines · audit    │  │ providers · compare     │
│ evidence           │  └──────┬──────────────────┘
└───────┬────────────┘         │ optional inference
        │                      │
┌───────▼──────────────────────▼─────────────┐
│ SQLite (dev/test) or Postgres (prod)       │
│ SQLAlchemy + Alembic                       │
└────────────────────────────────────────────┘
```

There is **no Go service** and **no Redis**. `redis_url` and the Compose Redis
service were removed in Phase 2 because nothing used them. Discovery and
orchestration run inside the HTTP request; there is no background queue yet.

## Trust boundary (the central invariant)

**AI models propose. The deterministic engine decides and executes.**

- The ASRI layer can emit text: hypotheses, rankings, explanations, proposed
  tests.
- It cannot cause a network request against a target, widen scope, or mark a
  finding verified. Those actions flow only through `artex.authorization`,
  `artex.engines` and operator-gated API routes.
- New in Phase 2: assessment creation/authorization and discovery start require
  the authenticated operator; `approved_by` is derived from the session and the
  request schema forbids it.

## Backend modules (actual)

| Module | Responsibility |
|---|---|
| `artex.config` | Settings from env vars (pydantic-settings). No secrets in code. |
| `artex.db` | SQLAlchemy engine/session. SQLite dev/test, Postgres prod. |
| `artex.models` | ORM: assessments, authorization, targets, assets, findings, evidence, discovery jobs, test environments/resources, write ledger, operator accounts/sessions, model calls, audit events. |
| `artex.schemas` | Pydantic request/response models. |
| `artex.authorization` | Deterministic scope/intensity/expiry gate + controlled-write extension (ADR-0009). |
| `artex.audit` | Append-only audit writes for gate decisions. |
| `artex.auth` | PBKDF2 passwords, server-side sessions, `current_account` (401) and `require_operator` (403), login throttling. |
| `artex.evidence.redaction` | Deterministic redaction before evidence is stored. |
| `artex.engines.discovery` | DNS/ports/HTTP/TLS/API-doc/sensitive-path probes over an injectable backend. |
| `artex.engines.accesscontrol` | Python AST analysis, deterministic checks, exposure paths, runtime persona verification, JSON/HTML report, multi-framework parsers, live SSRF-hardened HTTP backend. |
| `artex.engines.validation` | Controlled-write service, ledger, redacted HTTP evidence. |
| `artex.engines.blackbox` | URL-based crawl, JS/API extraction, OpenAPI/GraphQL detection, personas, host inventory. Not persisted yet. |
| `artex.engines.orchestrator` | 13-step workflow; gate is final authority; runs are returned but not stored yet. |
| `artex.engines.preflight` | Direct-egress check against neutral control hosts. |
| `artex.ai.*` | Model registry, router, providers (offline/Claude/Modal/OpenAI-compatible), ASRI comparison, usage guard (in-memory; `ModelCall` rows are not written yet). |
| `artex.api.*` | Routers: assessments, ai, discovery, operator, accesscontrol, blackbox. |

`engines/base.py` defines a generic `Engine` interface. Only the placeholder
`public_surface.py` used it; that placeholder was deleted in Phase 2. The
interface is kept for future engines but is not on any active code path today.

## Data model (core)

- **Assessment** 1—1 **Authorization** (who approved, when, scope hash, expiry,
  intensity, operator id).
- **Assessment** 1—N **Target** (domain / ip / cidr).
- **Assessment** 1—N **Asset** 1—N **Finding** 1—N **Evidence**.
- **DiscoveryJob** records one discovery run with params/stats.
- **TestEnvironment**, **TestResource**, **WriteLedger** support controlled
  validation.
- **OperatorAccount** / **OperatorSession** hold the single-operator auth state.
- **AuditEvent** is the append-only decision/action record.
- **ModelCall** is defined but currently never written (gap).

## Web app

- Next.js App Router in `web/`, TypeScript, Tailwind 4.
- Server components fetch FastAPI directly with the forwarded session cookie;
  the browser uses `/api/artex/*`, a route handler that proxies to FastAPI,
  forwards `Set-Cookie`, and removes the bearer token from a login response.
- `middleware.ts` redirects requests without a session cookie to `/login`.
- The shell has a collapsible desktop sidebar, a mobile drawer, a top bar with
  API health and operator identity, and all ten sections routed with honest
  "not built yet" states.

## AI request lifecycle

1. Engine builds a task with evidence context.
2. `router.route(task)` selects role/model and applies the budget guard.
3. Provider returns structured output + usage.
4. For multi-model tasks, `asri.compare()` runs the roles and diffs conclusions.
5. Output is advisory input to the engine — never an execution authorization.

## Known gaps (tracked in the plan)

- Product API for overview/findings/assets/audit/reports/settings/traffic.
- Trinity AI planner/workers/verifier with task memory and stored runs.
- Persisted black-box runs, HTTP exchanges and evidence viewer.
- Stored verification status and retest records.
- `ModelCall` persistence and a shared, restart-safe budget.
- Field-level evidence encryption.
- Application Docker images and clean-install test.
