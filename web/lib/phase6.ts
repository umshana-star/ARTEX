/** Phase 6 client helpers: HTTP exchanges, traffic filters and summary. */

export type TrafficItem = {
  id: string;
  method: string;
  url: string;
  host: string;
  target: string | null;
  status: number | null;
  status_class: string | null;
  duration_ms: number;
  created_at: string | null;
  run_id: string | null;
  discovery_job_id: string | null;
  assessment_id: string | null;
  finding_id: string | null;
  error: string | null;
  request_body_capped: boolean;
  response_body_capped: boolean;
};

export type TrafficFilters = {
  target: string;
  run: string;
  host: string;
  method: string;
  status_class: string;
  q: string;
  from: string;
  to: string;
  sort: string;
};

export type TrafficList = {
  items: TrafficItem[];
  total: number;
  page: number;
  page_size: number;
  showing: number;
};

export type TrafficBody = {
  body: string | null;
  body_size: number;
  body_capped: boolean;
  body_omitted: boolean;
};

export type TrafficDetail = TrafficItem & {
  assessment_name: string | null;
  request: TrafficBody & { method: string; url: string; headers: Record<string, string> };
  response: TrafficBody & { status: number | null; status_class: string | null; headers: Record<string, string> };
  timing: { duration_ms: number; started_at: string | null };
  finding: { id: string; title: string; severity: string; verification_status: string } | null;
  redacted: boolean;
  encrypted: boolean;
};

export type TrafficSummaryRow = {
  target: string;
  exchanges: number;
  status_2xx: number;
  status_3xx: number;
  status_4xx: number;
  status_5xx: number;
  errors: number;
  hosts: string[];
  avg_duration_ms: number;
  last_seen: string | null;
};

export type TrafficSummary = {
  items: TrafficSummaryRow[];
  total_exchanges: number;
  targets: number;
};

export const EMPTY_FILTERS: TrafficFilters = {
  target: "", run: "", host: "", method: "", status_class: "", q: "",
  from: "", to: "", sort: "-started",
};

export const STATUS_CLASSES = [
  { value: "", label: "Any status" },
  { value: "2xx", label: "2xx success" },
  { value: "3xx", label: "3xx redirect" },
  { value: "4xx", label: "4xx client" },
  { value: "5xx", label: "5xx server" },
];

export const METHODS = [
  { value: "", label: "Any method" },
  { value: "GET", label: "GET" },
  { value: "POST", label: "POST" },
  { value: "PUT", label: "PUT" },
  { value: "PATCH", label: "PATCH" },
  { value: "DELETE", label: "DELETE" },
  { value: "HEAD", label: "HEAD" },
  { value: "OPTIONS", label: "OPTIONS" },
];

export const SORTS = [
  { value: "-started", label: "Newest first" },
  { value: "started", label: "Oldest first" },
  { value: "-duration", label: "Slowest first" },
  { value: "duration", label: "Fastest first" },
  { value: "-status", label: "Status high to low" },
];

export function statusTone(status: number | null): "ok" | "warn" | "danger" | "blue" | "neutral" {
  if (status === null) return "neutral";
  if (status >= 500) return "danger";
  if (status >= 400) return "warn";
  if (status >= 300) return "blue";
  if (status >= 200) return "ok";
  return "neutral";
}

export function trafficQuery(filters: TrafficFilters, page: number, pageSize = 25): string {
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  for (const [key, value] of Object.entries(filters)) {
    if (value) query.set(key === "from" ? "from" : key === "to" ? "to" : key, value);
  }
  return query.toString();
}
