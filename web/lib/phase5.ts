/** Phase 5 client helpers: jobs, workers and Trinity types. */

export type JobState = "queued" | "running" | "completed" | "failed" | "cancelled";

export type JobStep = {
  id: string;
  index: number;
  role: "planner" | "worker" | "verifier" | string;
  name: string;
  state: string;
  detail: Record<string, unknown>;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
};

export type JobItem = {
  id: string;
  type: string;
  target: string | null;
  assessment_id: string | null;
  assessment_name: string | null;
  state: JobState;
  progress: number;
  progress_detail: string | null;
  operator: string;
  error: string | null;
  cancel_requested: boolean;
  result: Record<string, unknown>;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
};

export type JobDetail = JobItem & { steps: JobStep[] };

export type WorkerItem = {
  id: string;
  name: string;
  role: string;
  state: "idle" | "busy" | "offline";
  online: boolean;
  current_job_id: string | null;
  last_heartbeat: string | null;
  jobs_done: number;
  jobs_failed: number;
  note: string | null;
};

export type WorkerList = {
  items: WorkerItem[];
  total: number;
  online: number;
  busy: number;
  concurrency: number;
  offline_after_seconds: number;
};

export type TrinityIntent = {
  id: string;
  tool: string;
  target: string;
  why: string;
  scope_check: string;
  requires_approval: boolean;
};

export type TrinityPlan = {
  id: string;
  assessment_id: string;
  objective: string;
  target: string | null;
  status: "proposed" | "approved" | "refused";
  intents: TrinityIntent[];
  refusal: string | null;
  rationale: string | null;
  created_by: string;
  created_at: string | null;
  job_id: string | null;
  requires_approval?: boolean;
};

export type TrinityRun = JobDetail & {
  traces: Record<string, JobStep[]>;
  usage: {
    prompt_tokens: number;
    completion_tokens: number;
    cost_usd: number;
    steps: number;
  };
  plan: TrinityPlan | null;
};

export async function fetchJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api/artex${path}`, {
    ...init,
    headers: { accept: "application/json", ...(init.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    let message = `Request failed (HTTP ${res.status})`;
    try {
      const body = (await res.json()) as { error?: { message?: string }; detail?: string };
      if (body.error?.message) message = body.error.message;
      else if (typeof body.detail === "string") message = body.detail;
    } catch {
      // keep the status message
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export function formatDuration(ms: number | null): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  const seconds = Math.round(ms / 100) / 10;
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${Math.round(seconds - minutes * 60)}s`;
}

export function stateTone(state: JobState | string): "ok" | "danger" | "warn" | "blue" | "neutral" {
  if (state === "completed" || state === "idle") return "ok";
  if (state === "failed" || state === "cancelled" || state === "offline") return "danger";
  if (state === "running" || state === "busy") return "blue";
  if (state === "queued") return "warn";
  return "neutral";
}
