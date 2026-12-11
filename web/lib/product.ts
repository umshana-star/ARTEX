/** Types and fetchers for the Phase 3 product read API. */

export type Health = {
  database: string;
  ai_providers_configured: boolean;
  ai_mode: string;
  disk_writable: boolean;
};

export type ActivityItem = {
  id: string;
  created_at: string | null;
  actor: string;
  action: string;
  decision: string;
  assessment_id: string | null;
  detail: Record<string, unknown>;
};

export type ReportItem = {
  id: string;
  type: string;
  assessment_id: string;
  assessment_name: string;
  target: string | null;
  created_at: string | null;
  format: string;
  generated_by?: string;
  summary?: Record<string, unknown>;
  download_url: string;
  json_url: string;
};

export type Overview = {
  runs_active: number;
  runs_completed: number;
  authorized_targets: number;
  assets: number;
  findings_total: number;
  findings_by_severity: Record<string, number>;
  findings_verified: number;
  findings_unverified: number;
  recent_activity: ActivityItem[];
  latest_reports: ReportItem[];
  health: Health;
};

export type TargetItem = {
  id: string;
  kind: string;
  value: string;
  assessment_id: string;
  assessment_name: string;
  scope_status: "authorized" | "expired" | "draft";
  authorization: {
    id: string;
    approved_by: string;
    approved_at: string | null;
    expires_at: string | null;
    intensity: string;
    scope_hash: string;
  } | null;
  last_activity: string | null;
};

export type AssetItem = {
  id: string;
  kind: string;
  value: string;
  target: string | null;
  target_id: string | null;
  assessment_id: string;
  scope_ref: string;
  scope_status: "in_scope" | "out_of_scope" | "unknown";
  confidence: string;
  discovered_at: string | null;
  findings_count: number;
};

export type TargetDetail = TargetItem & { assets: AssetItem[] };

export type AssetDetail = AssetItem & {
  attributes: Record<string, unknown>;
  findings: Array<{
    id: string;
    title: string;
    severity: string;
    confidence: string;
    verified: boolean;
  }>;
};

export type Paged<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type TargetList = Paged<TargetItem>;
export type AssetList = Paged<AssetItem>;

export type GraphNode = {
  id: string;
  type: "target" | "asset";
  label: string;
  scope_status: string;
  detail_url: string | null;
  findings_count: number;
};

export type GraphEdge = { source: string; target: string; kind: string };

export type GraphData = {
  nodes: GraphNode[];
  edges: GraphEdge[];
  capped: boolean;
  generated_from: string;
};

export type FindingItem = {
  id: string;
  title: string;
  severity: string;
  confidence: string;
  verified: boolean;
  verification_status: "unverified" | "confirmed" | "rejected";
  verified_by: string;
  verified_at: string | null;
  engine: string;
  asset_id: string | null;
  asset_value: string | null;
  target: string | null;
  assessment_id: string;
  scope_ref: string;
  discovered_at: string | null;
};

export type FindingsPage = Paged<FindingItem> & { summary: Record<string, unknown> };

export type ActivityPage = Paged<ActivityItem>;

async function parse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed (HTTP ${res.status})`;
    try {
      const body = (await res.json()) as { error?: { message?: string } };
      if (body.error?.message) message = body.error.message;
    } catch {
      // keep the status message
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

/** Browser fetch through the same-origin API proxy. */
export async function clientGet<T>(
  path: string,
  params: Record<string, string | number | undefined> = {},
): Promise<T> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const qs = search.toString();
  const res = await fetch(`/api/artex${path}${qs ? `?${qs}` : ""}`, {
    cache: "no-store",
    headers: { accept: "application/json" },
  });
  return parse<T>(res);
}

export function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"] as const;

export const SEVERITY_COLOR: Record<string, string> = {
  critical: "var(--sev-critical)",
  high: "var(--sev-high)",
  medium: "var(--sev-medium)",
  low: "var(--sev-low)",
  info: "var(--sev-info)",
};
