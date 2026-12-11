# Phase 6 — HTTP exchange storage, Traffic Inspector, encryption at rest

Phase 6 records what the platform sends to a target, shows it, and protects it on
disk. It also makes the run queue survive a restart.

## What is stored

Every outbound HTTP request a run makes to a target writes one `http_exchanges`
row:

- run id (`jobs.id`), discovery job id, assessment, target, host
- method, full URL, request headers
- request body, its original size, and whether it was capped
- response status, response headers
- response body, its original size, and whether it was capped
- timing in milliseconds, timestamp, and the error text when there was no reply
- the linked finding, when the request produced one

The order is fixed: **redact, then cap, then encrypt**.

- Redaction masks `Authorization`, `Proxy-Authorization`, `Cookie`, `Set-Cookie`,
  `X-Api-Key`, `X-Auth-Token` and similar headers, credential query values, and
  credential pairs in bodies (`"api_key": "…"`, `token=…`, `password=…`). It also
  masks provider-style keys (`sk-…`, `ghp_…`, `glpat-…`, `xoxb-…`), JWTs, AWS
  keys, email addresses and card numbers.
- Caps are 16 KiB for a request body and 64 KiB for a response body. A capped row
  records `*_body_capped = true` and the original byte size, so it never looks
  complete. Binary bodies are not stored; only their size is kept.
- Bodies are written as AES-GCM envelopes. Headers are stored redacted.

## Encryption at rest

`backend/artex/security/crypto.py` holds the key handling.

- The key comes from `ARTEX_EVIDENCE_KEY` (64 hex characters or base64, 32 bytes).
- In dev and test, when the variable is unset, a 0600 key file is created once
  (`ARTEX_SECRET_KEY_FILE`, default `.artex-secret.key`).
- In production (`ARTEX_ENV=prod`) a missing key is a **startup error**. The app
  does not start and does not fall back to a file.
- Each stored value is `v1:<key id>:<base64url(nonce || ciphertext)>`. The key id
  is the first 12 hex characters of SHA-256 over the key.
- A wrong key raises `DecryptionError`. `GET /api/traffic/{id}` answers 409 with
  a clear message and writes a `traffic_decrypt_failed` audit row. It never
  returns a garbled body. The list and summary read metadata columns only, so one
  unreadable row does not break the inspector.
- `evidence.data` uses the same envelope. Rows written before Phase 6 stay
  readable (plain JSON is accepted on read) and are encrypted on the next write
  or by the rotation script.

### Key rotation

```bash
cd backend && . .venv/bin/activate
ARTEX_EVIDENCE_KEY=<new key> python scripts/rotate_evidence_key.py \
  --old-key-file /path/to/old.key [--dry-run]
```

The script re-encrypts `evidence.data` and both exchange bodies. It reports
`reencrypted`, `legacy`, `unreadable` and `rows`, and exits non-zero when a row
could not be opened with the old key. Keep the old key until the counts are clean.

## Traffic API

- `GET /api/traffic` — filters: `target`, `run`, `host`, `method`,
  `status_class` (`2xx`, `4`, `200-299`), `q` (URL or host search), `from`, `to`,
  `assessment_id`; sort (`started`, `-started`, `duration`, `-duration`, `status`,
  `-status`, `method`, `url`); `page`, `page_size`. Returns `items`, `total`,
  `showing`, `page`, `page_size`.
- `GET /api/traffic/summary` — per-target volume, 2xx/3xx/4xx/5xx counts, failed
  requests, hosts, average duration and last seen.
- `GET /api/traffic/{id}` — the full record: headers, decrypted bodies, sizes,
  caps, timing and the linked finding.

Reads are open to an operator and a reviewer. Anonymous reads are refused.

## Restart recovery

Queued jobs are rows, so they survive a restart on their own. A job that was
`running` has no executor after a restart, so startup marks it `failed` with the
reason "the runner restarted while this job was running…", resets busy workers to
idle, and writes a `job_interrupted` audit row. `POST /api/jobs/{id}/requeue`
puts a failed or cancelled job back in the queue with the same parameters; the
run detail page shows a **Re-queue** button.

## Limits

- Capture covers the discovery engine's HTTP probes. DNS, port and TLS probes are
  not HTTP and write no exchange row.
- A synchronous discovery request writes exchanges with an empty `run_id`; they
  are still linked to the discovery job and the assessment.
- The live probe reads at most a 2 KiB prefix of a body for its hash, but stores
  the response text it received, capped as above.
- Redaction is pattern based. A secret in an unusual format can pass through; the
  bodies are still encrypted at rest.
- The queue is still in process. Recovery marks interrupted work failed; it does
  not resume it automatically.
