/** Phase 4 client helpers: writes, settings and usage types. */

export type VerificationStatus = "unverified" | "confirmed" | "rejected";

export type EvidenceItem = {
  id: string;
  kind: string;
  summary: string;
  sha256: string;
  redacted: boolean;
  created_at: string | null;
};

export type RetestItem = {
  id: string;
  requested_at: string | null;
  requested_by: string;
  result: string;
  completed_at: string | null;
  note: string;
};

export type FindingDetail = {
  id: string;
  title: string;
  severity: string;
  confidence: string;
  verified: boolean;
  verification_status: VerificationStatus;
  verified_by: string;
  verified_at: string | null;
  engine: string;
  asset_id: string | null;
  asset_value: string | null;
  target: string | null;
  assessment_id: string;
  scope_ref: string;
  discovered_at: string | null;
  description: string;
  remediation: string;
  evidence: EvidenceItem[];
  retests: RetestItem[];
};

export type SecretEntry = {
  name: string;
  set: boolean;
  hint: string;
  updated_at: string;
};

export type AIProfile = {
  name: string;
  provider: "offline" | "claude" | "modal" | "openai_compatible";
  base_url: string | null;
  model: string;
  enabled: boolean;
};

export type Settings = {
  ai_providers: AIProfile[];
  workers: { concurrency: number };
  budgets: {
    monthly_usd: number;
    per_assessment_usd: number;
    max_tokens_per_task: number;
    max_tasks_per_run: number;
  };
  approval_policy: {
    require_operator_for_writes: boolean;
    require_confirmation: boolean;
    allowed_intensities: string[];
  };
  scope_rules: {
    default_intensity: string;
    deny_private_ranges: boolean;
    allowed_ports: number[];
    max_targets: number;
  };
  noise_profile: { level: string; rate_limit_per_second: number; timeout_seconds: number };
  secrets: SecretEntry[];
};

export type Usage = {
  month: string;
  month_totals: { calls: number; prompt_tokens: number; completion_tokens: number; cost_usd: number };
  all_time_totals: { calls: number; prompt_tokens: number; completion_tokens: number; cost_usd: number };
  by_role: Array<{ role: string; calls: number; cost_usd: number }>;
  by_model: Array<{
    model: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    cost_usd: number;
  }>;
  budget: {
    monthly_cap_usd: number;
    per_assessment_cap_usd: number;
    spent_month_usd: number;
    counter_month_usd: number;
    remaining_usd: number;
  };
};

export class ApiFieldsError extends Error {
  fields: Record<string, string>;
  status: number;

  constructor(status: number, message: string, fields: Record<string, string>) {
    super(message);
    this.name = "ApiFieldsError";
    this.status = status;
    this.fields = fields;
  }
}

export async function clientSend<T>(
  path: string,
  method: "POST" | "PUT",
  body?: unknown,
): Promise<T> {
  const res = await fetch(`/api/artex${path}`, {
    method,
    headers: { "content-type": "application/json", accept: "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) {
    let message = `Request failed (HTTP ${res.status})`;
    let fields: Record<string, string> = {};
    try {
      const data = (await res.json()) as {
        error?: { message?: string };
        fields?: Record<string, string>;
        detail?: string;
      };
      if (data.error?.message) message = data.error.message;
      else if (typeof data.detail === "string") message = data.detail;
      if (data.fields) fields = data.fields;
    } catch {
      // keep the status message
    }
    throw new ApiFieldsError(res.status, message, fields);
  }
  return (await res.json()) as T;
}

export function downloadHref(path: string): string {
  return `/api/artex${path}`;
}
