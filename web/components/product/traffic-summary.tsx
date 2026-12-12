"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { fetchJson, formatDuration } from "@/lib/phase5";
import type { TrafficSummary } from "@/lib/phase6";

type Props = {
  target?: string;
  assessmentId?: string;
  runId?: string;
  title?: string;
};

/** Compact per-target traffic summary. Links into the filtered inspector. */
export function TrafficSummaryCard({
  target,
  assessmentId,
  runId,
  title = "HTTP traffic",
}: Props) {
  const [summary, setSummary] = useState<TrafficSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const query = new URLSearchParams();
    if (target) query.set("target", target);
    if (assessmentId) query.set("assessment_id", assessmentId);
    if (runId) query.set("run", runId);
    fetchJson<TrafficSummary>(`/api/traffic/summary?${query.toString()}`)
      .then(setSummary)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : "The traffic summary could not be read."));
  }, [target, assessmentId, runId]);

  const href = target
    ? `/traffic?target=${encodeURIComponent(target)}`
    : "/traffic";

  return (
    <Card>
      <CardHeader
        title={title}
        description="Captured requests, how they ended, and the average time."
        action={
          <Link href={href} className="inline-flex items-center gap-1 text-[12px] text-accent hover:underline">
            Open inspector <ArrowUpRight className="size-3.5" aria-hidden="true" />
          </Link>
        }
      />
      <CardBody className="space-y-2">
        {error ? <p role="alert" className="text-[12px] text-[#fecaca]">{error}</p> : null}
        {!summary && !error ? <p className="text-[12px] text-muted">Reading traffic…</p> : null}
        {summary && summary.total_exchanges === 0 ? (
          <p className="text-[12px] text-muted">No HTTP request has been captured yet.</p>
        ) : null}
        {summary?.items.map((row) => (
          <div key={row.target} className="space-y-1 border-b border-line/70 pb-2 last:border-0 last:pb-0">
            <div className="flex flex-wrap items-center gap-2">
              <Link href={`/traffic?target=${encodeURIComponent(row.target)}`}
                className="min-w-0 flex-1 truncate font-mono text-[12px] text-ink hover:text-accent">
                {row.target}
              </Link>
              <span className="text-[11px] text-muted">
                {row.exchanges} request{row.exchanges === 1 ? "" : "s"}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="ok">{row.status_2xx} 2xx</Badge>
              {row.status_3xx ? <Badge tone="blue">{row.status_3xx} 3xx</Badge> : null}
              {row.status_4xx ? <Badge tone="warn">{row.status_4xx} 4xx</Badge> : null}
              {row.status_5xx ? <Badge tone="danger">{row.status_5xx} 5xx</Badge> : null}
              {row.errors ? <Badge tone="danger">{row.errors} failed</Badge> : null}
              <span className="ml-auto text-[11px] text-faint">
                avg {formatDuration(row.avg_duration_ms)}
              </span>
            </div>
          </div>
        ))}
        {summary && summary.total_exchanges > 0 ? (
          <p className="text-[11px] text-faint">
            {summary.total_exchanges} exchange{summary.total_exchanges === 1 ? "" : "s"} shown.
            Bodies are redacted and encrypted at rest.
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}
