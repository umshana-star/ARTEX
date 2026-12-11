# Phase 5 — real runs, worker registry and Trinity AI

## Jobs

A job is a row in `jobs` with a type (`discovery`, `retest`, `trinity`), target,
state (`queued`, `running`, `completed`, `failed`, `cancelled`), a 0–100
progress, the operator who started it, and its timing. A run executes in a daemon
thread (`artex/runtime/jobs.py`), never inside the request.

- `POST /api/jobs` queues a discovery or retest run (operator only).
- `GET /api/jobs` lists runs with state and type filters.
- `GET /api/jobs/{id}` returns the run with its step trace. This is the progress
  channel: one indexed row plus its steps, no invented numbers.
- `POST /api/jobs/{id}/cancel` stops a queued run at once and asks a running run
  to stop at its next checkpoint.

The synchronous discovery endpoint still runs in the request, and now also writes
a completed job row, so Operations shows one timeline.

Limits: the queue is in-process. A server restart loses a running thread; its job
row stays `running` and its worker is marked offline after 120 s without a
heartbeat. There is no external queue.

## Worker registry

`workers` holds a row per run worker: name, role, state, current job, last
heartbeat and the counters `jobs_done` / `jobs_failed`. The queue writes it on
start, on each progress update and on finish. `GET /api/workers` marks a worker
offline when its heartbeat is older than 120 s. It is a run registry, not an AI
model registry.

## Settings that change behaviour

The runtime reads the saved settings (`artex/settings_store.py`), and tests prove
each one:

- `workers.concurrency` caps how many queued jobs are claimed at once.
- `budgets.monthly_usd` / `per_assessment_usd` stop a run when spend from real
  `ModelCall` rows already meets the cap.
- `approval_policy.require_confirmation` marks every planned intent as needing
  approval, and a run without an approving operator fails before any tool runs.
- Enabled `ai_providers` profiles become the router's registry
  (`artex/ai/settings_profiles.py`), so the enabled profile serves the roles.

## Retest results

A retest can now run as a job. The runner re-evaluates the finding's stored
evidence: if the recorded exposure is still present it writes `failed`; with no
evidence it writes `error`. It does not contact the target again, and the note
says so. History is real: `retest_attempts.result`, `completed_at`, a note and a
`retest` evidence row.

## Trinity AI

- **Planner** (`build_plan`): refuses an objective that names a host outside the
  authorized scope, before any AI call, and records the refusal. It reads recorded
  findings and jobs and does not repeat that work. Each intent carries its tool,
  why it should run and its scope check. The model writes the rationale only.
- **Workers**: run only approved, still-in-scope intents through the existing
  engines. Each step writes a `job_steps` trace with timing, tokens and cost, and
  an `AuditEvent`.
- **Verification**: a finding is confirmed only when stored evidence exists, and
  rejected with a written reason otherwise. Every decision is audited.

Routes: `GET/POST /api/trinity/plan`, `POST /api/trinity/runs`,
`GET /api/trinity/runs/{id}`.

Limits: the planner's intent set is deterministic for the two available tools
(discovery and evidence review); the AI writes wording, not actions. A retest run
still does not re-contact the target.
