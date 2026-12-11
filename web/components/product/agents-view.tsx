"use client";

import { Bot, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { fetchJson, stateTone, type WorkerList } from "@/lib/phase5";

function timeAgo(iso: string | null): string {
  if (!iso) return "never";
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes}m ago` : `${Math.round(minutes / 60)}h ago`;
}

export function AgentsView({ initial }: { initial: WorkerList }) {
  const [data, setData] = useState<WorkerList>(initial);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number>(Date.now());
  const [paused, setPaused] = useState(false);
  const timer = useRef<number | null>(null);

  const load = useCallback(async () => {
    try {
      const next = await fetchJson<WorkerList>("/api/workers");
      setData(next);
      setError(null);
      setUpdatedAt(Date.now());
    } catch (err) {
      setError(err instanceof Error ? err.message : "The worker registry could not be read.");
    }
  }, []);

  useEffect(() => {
    if (paused) return;
    timer.current = window.setInterval(load, 3000);
    return () => {
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [load, paused]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12px] text-muted" role="status">
          {data.online} online · {data.busy} busy · concurrency {data.concurrency} · updated{" "}
          {timeAgo(new Date(updatedAt).toISOString())}
          {paused ? " · polling paused" : ""}
        </p>
        <div className="flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => setPaused((p) => !p)}>
            {paused ? "Resume polling" : "Pause polling"}
          </Button>
          <Button size="sm" variant="secondary" icon={<RefreshCw className="size-3.5" aria-hidden="true" />}
            onClick={load}>
            Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
          {error}
        </p>
      ) : null}

      {data.items.length === 0 ? (
        <div className="panel">
          <EmptyState
            title="No workers have registered"
            description="A worker appears here when a run starts. Nothing is shown until a real run writes a registry row."
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data.items.map((worker) => (
            <Card key={worker.id}>
              <CardHeader
                title={worker.name}
                description={`${worker.role} · heartbeat ${timeAgo(worker.last_heartbeat)}`}
                action={<Badge tone={stateTone(worker.state)}>{worker.state}</Badge>}
              />
              <CardBody className="space-y-2 text-[12px]">
                <Row label="Current job">
                  {worker.current_job_id ? (
                    <a className="font-mono text-[11px] text-accent hover:underline"
                      href={`/operations/${worker.current_job_id}`}>
                      {worker.current_job_id.slice(0, 8)}…
                    </a>
                  ) : (
                    <span className="text-muted">none</span>
                  )}
                </Row>
                <Row label="Jobs done">
                  <span className="font-mono text-ink">{worker.jobs_done}</span>
                </Row>
                <Row label="Jobs failed">
                  <span className="font-mono text-ink">{worker.jobs_failed}</span>
                </Row>
                {worker.note ? (
                  <p className="border-t border-line pt-2 text-[11px] text-faint">{worker.note}</p>
                ) : null}
                {!worker.online ? (
                  <p className="text-[11px] text-muted">
                    Offline: no heartbeat within {data.offline_after_seconds}s. The job it held may
                    have ended with the process.
                  </p>
                ) : null}
              </CardBody>
            </Card>
          ))}
        </div>
      )}

      <p className="flex items-start gap-2 text-[11px] text-faint">
        <Bot className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
        A worker is a run worker, not an AI model. The registry shows only rows the queue has
        written and marks a silent worker offline after {data.offline_after_seconds}s.
      </p>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-muted">{label}</span>
      {children}
    </div>
  );
}
