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
| `GET /api/findings/{id}` | one finding with evidence metadata |
| `GET /api/activity` | audit rows, newest first, paginated |
| `GET /api/reports` | generated access-control reports with a working download link |

## What is derived, and why

- **Verification**: there is no separate verification column. A finding counts as
  verified only when `confidence == verified`, which the runtime verifier sets
  after a matched, unauthorized runtime request. Everything else is unverified.
- **Graph**: the graph is built from stored targets and assets (`scoped_to`
  edges). There is no persisted topology, and the response says so in
  `generated_from`. The UI repeats that this is not observed network topology.
- **Reports**: reports are generated on demand, not stored. `/api/reports`
  lists one entry per assessment that has `access_control` findings; its
  `created_at` is the newest such finding and its link points at the existing
  HTML/JSON report endpoints.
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
- that the report download link returns HTML for the operator.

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
