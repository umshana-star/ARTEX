# ARTEX Security Model

This document describes the enforced security controls. It complements
`docs/adr/ADR-0009-controlled-validation-gate.md` and `docs/PHASE5_SPEC.md`.

## Operator authentication (single-operator model)

ARTEX recognises **one designated operator account**. Identity is established
**server-side** and is never taken from a request field.

- **Mechanism:** server-side sessions. On `POST /operator/login` the server
  verifies the password (PBKDF2-HMAC-SHA256 + per-account salt) and issues an
  opaque session token. Only the token's **SHA-256 hash** is stored, so a DB
  leak does not expose live tokens. The token is returned once and set as an
  HttpOnly, SameSite=strict cookie; clients may also send `Authorization: Bearer`.
- **Identity resolution:** `require_operator` resolves the presented token to a
  stored `OperatorSession` → `OperatorAccount`. `operator_id` is read from that
  record. It is **fail-closed**: missing, unknown, expired, revoked, or
  inactive-account tokens → `401`; an authenticated non-operator identity → `403`.
- **AI / engines / workers** hold no session token and therefore cannot satisfy
  `require_operator`; privileged operations are unreachable to them via the API.
  They can only *propose* actions; the deterministic gate and operator-authored
  records decide.
- **Bootstrap:** set `ARTEX_OPERATOR_USERNAME` + `ARTEX_OPERATOR_PASSWORD` to
  seed the operator on first startup; rotate the password after first login.
  Sessions expire after `ARTEX_SESSION_TTL_MINUTES` (default 720).

## Gated routes (Phase 2)

- **Operator-only:** assessment create, assessment authorize, discovery start,
  discovery ASRI analyze, `/ai/compare`, orchestrate, black-box, access-control
  analyze, and all existing operator routes.
- **Authenticated account (reviewer read role):** assessment list/detail,
  scope-check, discovery job list/detail/assets/findings, `/ai/models`.
- **Public:** `/health` and `/operator/login` only.
- `POST /assessments/{id}/authorize` no longer accepts `approved_by`; the field is
  forbidden (422) and the server stores `operator:<username>` plus the operator id.

## Login throttling and CORS

- Failed logins are counted per `username + client IP`. After
  `ARTEX_LOGIN_MAX_ATTEMPTS` (default 5) inside
  `ARTEX_LOGIN_WINDOW_SECONDS` (default 300), further attempts return `429` with
  `Retry-After` for `ARTEX_LOGIN_LOCKOUT_SECONDS` (default 300). A successful
  login clears the counter. Counters are in-process: with multiple API workers,
  each worker keeps its own counter. Use one worker behind a rate-limiting proxy
  if you need a global limit.
- CORS is opt-in per origin via `ARTEX_CORS_ORIGINS` (comma-separated, default
  `http://localhost:3000`). Credentials are allowed only for those origins. The
  production web app uses a same-origin proxy, so the list can be empty there.

## Privileged endpoints

All of these require the authenticated operator and write an immutable
`AuditEvent` (actor = `operator:<username>`, with `operator_id`):

| Endpoint | Action |
|----------|--------|
| `POST /assessments/{id}/test-environments` | create a test environment (operator sets name/classification/isolation/scope) |
| `POST /test-environments/{id}/approve` | approve it; `approved_by` is the server-side operator id |
| `POST /assessments/{id}/test-resources` | register an **ARTEX-created, disposable** test resource (origin forced server-side) |
| `POST /assessments/{id}/controlled-writes/grant` | grant controlled writes; `operator_id`/`granted_by` server-side |
| `POST /assessments/{id}/controlled-writes/confirm` | issue the fresh per-assessment confirmation; `confirmed_by` server-side |

Each endpoint:
- requires authenticated operator identity (derived server-side),
- validates inputs and checks scope **before** changing state (e.g. an
  environment's `scope_targets` must be a subset of the assessment scope),
- **rejects** any attempt to override approval/operator fields — request schemas
  use `extra="forbid"`, so sending `operator_id`, `approved_by`, `approved`,
  `granted_by`, etc. returns `422`,
- fails closed if authentication/authorization cannot be established.

## Controls preserved (unchanged by this work)

The authentication layer sits **in front of** — and does not replace — the
deterministic controls:

- **Scope / intensity / expiry / deny-by-default** in `authorize()`.
- **Controlled-write gate** (ADR-0009): validated intensity, operator grant,
  fresh per-assessment confirmation, approved isolated **non-production**
  environment (production is read-only; ambiguous/unclassified fail closed),
  ARTEX-created disposable resource in scope, reversibility + safety classifier,
  credential isolation.
- **Evidence redaction** (deterministic) + integrity hashes + provenance.
- **Audit + WriteLedger** for every allow/deny and every controlled write.

The operator endpoints only set the operator-authored inputs the gate reads;
the gate still independently re-validates **every** write.

## Regression coverage

`backend/tests/test_security_gates.py` asserts the Phase 2 gate matrix: every
route rejected without a session (401), reviewer accounts allowed on reads but
rejected on writes (403), operator allowed on writes, `approved_by` spoofing
rejected (422), audit rows written, and login throttling locking out after 5
failures. `test_operator_auth.py` covers unauthenticated approval/grant,
client-side `operator_id` spoofing, revoked and expired sessions,
server-derived `approved_by`, and production-read-only end-to-end.
