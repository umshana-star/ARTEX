# Product read API (Phase 3)

The browser app reads data from `/api/*` on the FastAPI service. All routes need
a session. Reads allow the operator and any authenticated reviewer account.

Rules held by every route:

- **No invented values.** If a source does not exist yet (for example a worker
  registry), the field is absent. Null timestamps are returned as `null`.
- **One error shape.** Every error returns
  `{"error": {"code": "...", "message": "..."}}`. The legacy `detail` key is
  kept for existing clients.
- **Validated input.** Path ids must be 32 hex characters; bad values return 422.
  Sort and filter values are closed lists, not free strings.
- **Bounded output.** `page_size` is 1–100, pages start at 1, graph nodes are
  capped (default 200, max 500).

## Routes

| Route | Returns |
|---|---|
| `GET /api/overview` | run counts, authorized targets, assets, findings by severity, verified/unverified, recent activity, latest reports, health |
| `GET /api/targets` | authorized targets with scope status, authorization record, last activity; search, scope filter, sort, pagination |
| `GET /api/targets/{id}` | one target plus its assets |
| `GET /api/assets` | assets with type, target, scope status, discovered_at and findings count; search, scope/type filter, sort, pagination |
| `GET /api/assets/graph` | target → asset nodes and edges, capped, with node type and scope status |
| `GET /api/assets/{id}` | one asset with stored attributes and its findings |
| `GET /api/findings` | findings with severity, asset, target, verification state, discovery date; filters, sort, summary block |
| `GET /api/findings/{id}` | one finding with evidence metadata, verification and retest history |
| `GET /api/activity` | audit rows, newest first, paginated; actor, action, decision and date-range filters |
| `GET /api/reports` | stored report records, newest first |
| `POST /api/reports/generate` | generates a report and writes a stored record (operator) |
| `GET /api/reports/{id}/download?format=html\|json` | the stored report content |
| `POST /api/findings/{id}/verification` | set confirmed/rejected/unverified with who and when (operator) |
| `POST /api/findings/{id}/retests` | create a pending retest attempt (operator) |
| `GET/PUT /api/settings` | safe settings and write-only secrets; PUT is operator-only |
| `GET /api/usage` | token and cost totals from `ModelCall` rows, plus budget counters |

## What is derived, and why

- **Verification**: `verification_status` is a real column with `verified_by`
  and `verified_at`. It is set only by an operator through
  `POST /api/findings/{id}/verification`; existing rows were backfilled as
  `unverified`. `confidence` is still written and returned, but it no longer
  decides verification.
- **Graph**: the graph is built from stored targets and assets (`scoped_to`
  edges). There is no persisted topology, and the response says so in
  `generated_from`. The UI repeats that this is not observed network topology.
- **Reports**: a report exists only after it is generated. Generating writes
  one `reports` row with its HTML and JSON content, type, target, author and
  time. `/api/reports` reads those rows, and the legacy live HTML/JSON endpoints
  still render on demand.
- **Secrets**: `SecretSetting` rows store AES-GCM ciphertext plus a last-four
  hint. The API never returns the value, only `{name, set, hint, updated_at}`.
- **Usage**: totals are SQL sums over `ModelCall` rows written on every AI call,
  including free offline calls. The monthly cap counter is also persisted in
  `budget_state`; on a restart the router reloads spend from `ModelCall`.
- **Scoped health**: `database` is a real `SELECT 1`; `disk_writable` writes and
  removes a temporary file; `ai_providers_configured` is a boolean derived from
  configuration. No key, name or value is returned.

## Role tests

`backend/tests/test_product_api.py` pins:

- 401 for each route without a session, with the error shape,
- 200 for a reviewer account on every route,
- response shapes (exact key sets for overview and assets),
- filter, sort, pagination and total counts,
- 404 for unknown ids and 422 for malformed ids and parameters,
- that the stored report downloads return HTML and JSON for the operator,
- verification and retest writes are operator-only, and field-level settings
  errors name the exact field.

## End-to-end check

`backend/scripts/e2e_phase3.py` creates an operator session, creates and
authorizes an assessment on the labelled test target `phase3.local.test`, runs
the real discovery pipeline against an injected synthetic probe backend (no
sockets, no DNS), runs the real access-control analyzer on a temporary local
source tree, then checks the overview and asset endpoints against the stored
rows. It never contacts a host outside the sandbox.

```bash
cd backend && . .venv/bin/activate && python scripts/e2e_phase3.py
```
