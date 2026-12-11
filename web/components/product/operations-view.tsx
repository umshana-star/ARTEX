"use client";

import { Ban, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/product";
import {
  fetchJson,
  formatDuration,
  stateTone,
  type JobItem,
  type JobState,
} from "@/lib/phase5";

const STATES: Array<{ value: string; label: string }> = [
  { value: "", label: "All states" },
  { value: "queued", label: "Queued" },
  { value: "running", label: "Running" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
];

export function OperationsView({ initial, total }: { initial: JobItem[]; total: number }) {
  const { push } = useToast();
  const [jobs, setJobs] = useState<JobItem[]>(initial);
  const [count, setCount] = useState(total);
  const [state, setState] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const filter = useRef(state);
  filter.current = state;

  const load = useCallback(async () => {
    const query = new URLSearchParams({ page_size: "50" });
    if (filter.current) query.set("state", filter.current);
    try {
      const body = await fetchJson<{ items: JobItem[]; total: number }>(
        `/api/jobs?${query.toString()}`,
      );
      setJobs(body.items);
      setCount(body.total);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The job list could not be read.");
    }
  }, []);

  useEffect(() => {
    const id = window.setInterval(load, 3000);
    return () => window.clearInterval(id);
  }, [load]);

  async function cancel(job: JobItem) {
    setBusy(job.id);
    try {
      await fetchJson(`/api/jobs/${job.id}/cancel`, { method: "POST" });
      push("Cancel requested for the job.", "success");
      await load();
    } catch (err) {
      push(err instanceof Error ? err.message : "The job could not be cancelled.", "error");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12px] text-muted">
          {count === 0 ? "No runs recorded." : `${count} run${count === 1 ? "" : "s"} recorded.`}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by state"
            value={state}
            onChange={(event) => {
              setState(event.target.value);
              filter.current = event.target.value;
              void load();
            }}
            className="h-8 rounded-md border border-line-strong bg-canvas-2 px-2 text-[13px] text-ink"
          >
            {STATES.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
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

      <div className="panel overflow-hidden">
        {jobs.length === 0 ? (
          <EmptyState
            title={state ? `No runs in state “${state}”` : "No runs yet"}
            description="Start a discovery run from Targets & Assets, or a Trinity run. Each run writes a job row."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table w-full min-w-[860px] text-left text-[13px]">
              <caption className="sr-only">Runs</caption>
              <thead>
                <tr className="border-b border-line">
                  <th scope="col" className="px-4 py-2.5">Type</th>
                  <th scope="col" className="px-4 py-2.5">State</th>
                  <th scope="col" className="px-4 py-2.5">Target</th>
                  <th scope="col" className="px-4 py-2.5">Operator</th>
                  <th scope="col" className="px-4 py-2.5">Progress</th>
                  <th scope="col" className="px-4 py-2.5">Duration</th>
                  <th scope="col" className="px-4 py-2.5">Started</th>
                  <th scope="col" className="px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id} className="border-b border-line/70 last:border-0 hover:bg-surface-2/60">
                    <td className="px-4 py-2.5">
                      <Link href={`/operations/${job.id}`} className="font-medium text-ink hover:text-accent">
                        {job.type}
                      </Link>
                      <span className="block font-mono text-[10px] text-faint">{job.id.slice(0, 8)}</span>
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge tone={stateTone(job.state as JobState)}>{job.state}</Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="block max-w-[200px] truncate font-mono text-[11px] text-ink">
                        {job.target ?? "—"}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-muted">{job.operator || "—"}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-20 overflow-hidden rounded-full bg-surface-3">
                          <div className="h-full rounded-full bg-accent" style={{ width: `${job.progress}%` }} />
                        </div>
                        <span className="font-mono text-[11px] text-muted">{job.progress}%</span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-muted">{formatDuration(job.duration_ms)}</td>
                    <td className="px-4 py-2.5 text-muted">{formatDate(job.started_at ?? job.created_at)}</td>
                    <td className="px-4 py-2.5 text-right">
                      {job.state === "queued" || job.state === "running" ? (
                        <Button size="sm" variant="danger" disabled={busy === job.id || job.cancel_requested}
                          icon={<Ban className="size-3.5" aria-hidden="true" />}
                          onClick={() => cancel(job)}
                          title={job.cancel_requested ? "A cancel is already requested" : "Cancel this run"}>
                          {job.cancel_requested ? "Cancelling" : "Cancel"}
                        </Button>
                      ) : (
                        <Link href={`/operations/${job.id}`}
                          className="text-[12px] text-muted hover:text-ink">
                          Details
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <p className="text-[11px] text-faint">
        Progress is written by the run itself. A queued run waits for the saved worker concurrency.
      </p>
    </div>
  );
}
