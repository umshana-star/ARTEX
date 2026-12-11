"use client";

import { ChevronLeft, ChevronRight, Copy, RefreshCw, Search, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/product";
import { formatDuration, fetchJson } from "@/lib/phase5";
import {
  EMPTY_FILTERS,
  METHODS,
  SORTS,
  STATUS_CLASSES,
  statusTone,
  trafficQuery,
  type TrafficDetail,
  type TrafficFilters,
  type TrafficItem,
  type TrafficList,
} from "@/lib/phase6";

const PAGE_SIZE = 25;

type Props = {
  initial: TrafficList;
  targets: Array<{ value: string; name: string }>;
  initialFilters: Partial<TrafficFilters>;
};

export function TrafficView({ initial, targets, initialFilters }: Props) {
  const { push } = useToast();
  const [filters, setFilters] = useState<TrafficFilters>({
    ...EMPTY_FILTERS, ...initialFilters,
  });
  const [data, setData] = useState<TrafficList>(initial);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(initial.items[0]?.id ?? null);
  const [detail, setDetail] = useState<TrafficDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const rowRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const request = useRef(0);

  const load = useCallback(async (nextFilters: TrafficFilters, nextPage: number) => {
    const ticket = ++request.current;
    setLoading(true);
    try {
      const body = await fetchJson<TrafficList>(
        `/api/traffic?${trafficQuery(nextFilters, nextPage, PAGE_SIZE)}`,
      );
      if (ticket !== request.current) return;
      setData(body);
      setError(null);
      setSelectedId((current) =>
        current && body.items.some((item) => item.id === current)
          ? current
          : body.items[0]?.id ?? null);
    } catch (err) {
      if (ticket !== request.current) return;
      setError(err instanceof Error ? err.message : "The traffic list could not be read.");
    } finally {
      if (ticket === request.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(filters, page);
  }, [filters, page, load]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let alive = true;
    setDetailLoading(true);
    fetchJson<TrafficDetail>(`/api/traffic/${selectedId}`)
      .then((body) => {
        if (!alive) return;
        setDetail(body);
        setDetailError(null);
      })
      .catch((err: unknown) => {
        if (!alive) return;
        setDetail(null);
        setDetailError(err instanceof Error ? err.message : "The exchange could not be read.");
      })
      .finally(() => {
        if (alive) setDetailLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedId]);

  function setFilter(key: keyof TrafficFilters, value: string) {
    setPage(1);
    setFilters((current) => ({ ...current, [key]: value }));
  }

  function onRowKey(event: React.KeyboardEvent<HTMLButtonElement>, index: number) {
    const items = data.items;
    let next = index;
    if (event.key === "ArrowDown" || event.key === "j") next = Math.min(index + 1, items.length - 1);
    else if (event.key === "ArrowUp" || event.key === "k") next = Math.max(index - 1, 0);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = items.length - 1;
    else return;
    event.preventDefault();
    setSelectedId(items[next].id);
    rowRefs.current[next]?.focus();
  }

  async function copy(text: string, what: string) {
    try {
      await navigator.clipboard.writeText(text);
      push(`${what} copied.`, "success");
    } catch {
      push("The clipboard is not available in this browser.", "error");
    }
  }

  const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
  const showing = data.items.length;

  return (
    <div className="space-y-3">
      <form
        className="panel grid grid-cols-1 gap-2 p-3 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(event) => {
          event.preventDefault();
          void load(filters, page);
        }}
      >
        <label className="flex flex-col gap-1 text-[11px] text-faint">
          Target
          <select
            value={filters.target}
            onChange={(event) => setFilter("target", event.target.value)}
            className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 text-[13px] text-ink"
          >
            <option value="">Any target</option>
            {targets.map((target) => (
              <option key={target.value} value={target.value}>{target.value}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-faint">
          Method
          <select
            value={filters.method}
            onChange={(event) => setFilter("method", event.target.value)}
            className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 text-[13px] text-ink"
          >
            {METHODS.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-faint">
          Status
          <select
            value={filters.status_class}
            onChange={(event) => setFilter("status_class", event.target.value)}
            className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 text-[13px] text-ink"
          >
            {STATUS_CLASSES.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-faint">
          Sort
          <select
            value={filters.sort}
            onChange={(event) => setFilter("sort", event.target.value)}
            className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 text-[13px] text-ink"
          >
            {SORTS.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-faint sm:col-span-2">
          Search URL or host
          <span className="relative">
            <Search className="pointer-events-none absolute left-2 top-2 size-4 text-faint" aria-hidden="true" />
            <input
              value={filters.q}
              onChange={(event) => setFilter("q", event.target.value)}
              placeholder="/.env, api, etc."
              className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 pl-8 pr-2 text-[13px] text-ink placeholder:text-faint"
            />
          </span>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-faint">
          Run id
          <input
            value={filters.run}
            onChange={(event) => setFilter("run", event.target.value)}
            placeholder="32 hex characters"
            className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 font-mono text-[12px] text-ink placeholder:text-faint"
          />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-[11px] text-faint">
            From
            <input
              type="date"
              value={filters.from}
              onChange={(event) => setFilter("from", event.target.value)}
              className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 text-[12px] text-ink"
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-faint">
            To
            <input
              type="date"
              value={filters.to}
              onChange={(event) => setFilter("to", event.target.value)}
              className="h-8 w-full rounded-md border border-line-strong bg-canvas-2 px-2 text-[12px] text-ink"
            />
          </label>
        </div>
        <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-4">
          <Button size="sm" type="submit" variant="secondary"
            icon={<RefreshCw className="size-3.5" aria-hidden="true" />}>
            Apply filters
          </Button>
          <Button size="sm" type="button" variant="ghost"
            onClick={() => { setFilters({ ...EMPTY_FILTERS }); setPage(1); }}>
            Reset
          </Button>
          <p className="ml-auto text-[12px] text-muted" aria-live="polite">
            {loading ? "Reading exchanges…" : `Showing ${showing} of ${data.total}`}
          </p>
        </div>
      </form>

      {error ? (
        <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
          {error}
        </p>
      ) : null}

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div className="panel overflow-hidden">
          {data.items.length === 0 ? (
            <EmptyState
              title={loading ? "Reading exchanges" : "No exchange matches these filters"}
              description="Every outbound HTTP request to a target is recorded. Clear a filter, or run a discovery on an authorized target."
            />
          ) : (
            <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto" aria-label="HTTP exchanges">
              {data.items.map((item, index) => (
                <li key={item.id}>
                  <button
                    ref={(node) => { rowRefs.current[index] = node; }}
                    type="button"
                    aria-current={item.id === selectedId ? "true" : undefined}
                    onClick={() => setSelectedId(item.id)}
                    onKeyDown={(event) => onRowKey(event, index)}
                    className={`flex w-full flex-col gap-1 px-3 py-2 text-left transition-colors hover:bg-surface-2/70 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                      item.id === selectedId ? "bg-surface-2" : ""
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      <Badge tone="neutral">{item.method}</Badge>
                      <Badge tone={statusTone(item.status)}>{item.status ?? "no reply"}</Badge>
                      <span className="ml-auto shrink-0 font-mono text-[11px] text-muted">
                        {formatDuration(item.duration_ms)}
                      </span>
                    </span>
                    <span className="block truncate font-mono text-[12px] text-ink">{item.url}</span>
                    <span className="flex items-center gap-2 text-[11px] text-faint">
                      <span className="truncate">{item.target ?? item.host}</span>
                      {item.finding_id ? <span>· finding</span> : null}
                      {item.response_body_capped ? <span>· capped</span> : null}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex items-center justify-between border-t border-line px-3 py-2">
            <Button size="sm" variant="ghost" disabled={page <= 1}
              icon={<ChevronLeft className="size-3.5" aria-hidden="true" />}
              onClick={() => setPage((p) => Math.max(1, p - 1))}>
              Previous
            </Button>
            <span className="text-[11px] text-faint">Page {page} of {pages}</span>
            <Button size="sm" variant="ghost" disabled={page >= pages}
              onClick={() => setPage((p) => Math.min(pages, p + 1))}>
              Next
              <ChevronRight className="ml-1 size-3.5" aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="panel min-h-[320px] overflow-hidden">
          {detailError ? (
            <div role="alert" className="space-y-2 p-4">
              <p className="text-[13px] font-medium text-[#fecaca]">This record can not be opened</p>
              <p className="text-[13px] text-muted">{detailError}</p>
            </div>
          ) : detailLoading && !detail ? (
            <p className="p-4 text-[13px] text-muted">Reading the exchange…</p>
          ) : !detail ? (
            <EmptyState title="Select an exchange"
              description="Pick a row to see its request and response, the timings and the linked finding." />
          ) : (
            <div className="max-h-[70vh] space-y-3 overflow-y-auto p-4">
              <header className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="neutral">{detail.method}</Badge>
                  <Badge tone={statusTone(detail.response.status)}>
                    {detail.response.status ?? "no reply"}
                  </Badge>
                  <span className="font-mono text-[11px] text-muted">
                    {formatDuration(detail.timing.duration_ms)}
                  </span>
                  <span className="ml-auto flex items-center gap-1 text-[10px] text-faint">
                    <ShieldCheck className="size-3" aria-hidden="true" /> redacted · encrypted at rest
                  </span>
                </div>
                <p className="break-all font-mono text-[12px] text-ink">{detail.url}</p>
                <p className="text-[11px] text-faint">
                  {formatDate(detail.created_at)} · {detail.target ?? detail.host}
                  {detail.run_id ? (
                    <>
                      {" · "}
                      <Link href={`/operations/${detail.run_id}`} className="text-accent hover:underline">
                        run
                      </Link>
                    </>
                  ) : null}
                </p>
                {detail.error ? (
                  <p className="rounded border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-2 py-1 text-[12px] text-[#fecaca]">
                    {detail.error}
                  </p>
                ) : null}
              </header>

              {detail.finding ? (
                <Link href={`/findings/${detail.finding.id}`}
                  className="flex items-center gap-2 rounded-md border border-line bg-canvas-2/60 px-3 py-2">
                  <Badge tone={detail.finding.severity === "high" || detail.finding.severity === "critical" ? "danger" : "warn"}>
                    {detail.finding.severity}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-[12px] text-ink">{detail.finding.title}</span>
                  <span className="text-[11px] text-faint">finding →</span>
                </Link>
              ) : null}

              <section aria-labelledby="request-heading" className="space-y-2">
                <h2 id="request-heading" className="text-[12px] uppercase tracking-[0.08em] text-faint">
                  Request
                </h2>
                <HeaderList headers={detail.request.headers} />
                <BodyBlock
                  label="Request body"
                  body={detail.request.body}
                  size={detail.request.body_size}
                  capped={detail.request.body_capped}
                  omitted={detail.request.body_omitted}
                  onCopy={copy}
                />
              </section>

              <section aria-labelledby="response-heading" className="space-y-2">
                <h2 id="response-heading" className="text-[12px] uppercase tracking-[0.08em] text-faint">
                  Response
                </h2>
                <HeaderList headers={detail.response.headers} />
                <BodyBlock
                  label="Response body"
                  body={detail.response.body}
                  size={detail.response.body_size}
                  capped={detail.response.body_capped}
                  omitted={detail.response.body_omitted}
                  onCopy={copy}
                />
              </section>
            </div>
          )}
        </div>
      </div>
      <p className="text-[11px] text-faint">
        Use ↑ and ↓ (or j and k) to move between rows. Bodies are redacted before they are stored,
        capped at a fixed size with the original size kept, and encrypted at rest.
      </p>
    </div>
  );
}

function HeaderList({ headers }: { headers: Record<string, string> }) {
  const entries = Object.entries(headers ?? {});
  if (entries.length === 0) {
    return <p className="text-[12px] text-muted">No headers recorded.</p>;
  }
  return (
    <dl className="grid grid-cols-1 gap-1 rounded-md border border-line bg-canvas-2/60 p-2 text-[12px] sm:grid-cols-2">
      {entries.map(([key, value]) => (
        <div key={key} className="min-w-0">
          <dt className="truncate font-mono text-[11px] text-faint">{key}</dt>
          <dd className="break-all font-mono text-[11px] text-ink">{String(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function BodyBlock({
  label,
  body,
  size,
  capped,
  omitted,
  onCopy,
}: {
  label: string;
  body: string | null;
  size: number;
  capped: boolean;
  omitted: boolean;
  onCopy: (text: string, what: string) => void;
}) {
  return (
    <div className="rounded-md border border-line bg-canvas-2">
      <div className="flex items-center gap-2 border-b border-line px-2 py-1">
        <span className="text-[11px] text-muted">{label}</span>
        <span className="font-mono text-[10px] text-faint">{size} bytes</span>
        {capped ? <Badge tone="warn">capped</Badge> : null}
        {omitted ? <Badge tone="neutral">binary, not stored</Badge> : null}
        {body ? (
          <button
            type="button"
            onClick={() => onCopy(body, label)}
            className="ml-auto inline-flex items-center gap-1 text-[11px] text-muted hover:text-ink"
          >
            <Copy className="size-3" aria-hidden="true" /> Copy
          </button>
        ) : null}
      </div>
      {body ? (
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words p-2 font-mono text-[11px] leading-5 text-ink">
          {body}
        </pre>
      ) : (
        <p className="px-2 py-3 text-[12px] text-muted">
          {omitted ? "Binary content. Only the size is kept." : "No body was sent or returned."}
        </p>
      )}
    </div>
  );
}
