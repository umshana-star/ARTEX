"use client";

import { Ban, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { TrafficSummaryCard } from "@/components/product/traffic-summary";
import { useToast } from "@/components/ui/toast";
import { formatDate } from "@/lib/product";
import {
  fetchJson,
  formatDuration,
  stateTone,
  type JobDetail,
  type JobState,
} from "@/lib/phase5";

export function JobDetailView({ initial }: { initial: JobDetail }) {
  const { push } = useToast();
  const [job, setJob] = useState<JobDetail>(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const live = job.state === "queued" || job.state === "running";

  const load = useCallback(async () => {
    try {
      setJob(await fetchJson<JobDetail>(`/api/jobs/${initial.id}`));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The run could not be refreshed.");
    }
  }, [initial.id]);

  useEffect(() => {
    if (!live) return;
    const id = window.setInterval(load, 2000);
    return () => window.clearInterval(id);
  }, [live, load]);

  async function requeue() {
    setBusy(true);
    try {
      await fetchJson(`/api/jobs/${job.id}/requeue`, { method: "POST" });
      push("The run is queued again.", "success");
      await load();
    } catch (err) {
      push(err instanceof Error ? err.message : "The job could not be re-queued.", "error");
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    setBusy(true);
    try {
      await fetchJson(`/api/jobs/${job.id}/cancel`, { method: "POST" });
      push("Cancel requested. The run stops at its next checkpoint.", "success");
      await load();
    } catch (err) {
      push(err instanceof Error ? err.message : "The job could not be cancelled.", "error");
    } finally {
      setBusy(false);
    }
  }

  const usage = job.steps.reduce(
    (sum, step) => ({
      prompt: sum.prompt + step.prompt_tokens,
      completion: sum.completion + step.completion_tokens,
      cost: sum.cost + step.cost_usd,
    }),
    { prompt: 0, completion: 0, cost: 0 },
  );

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
              {job.type} run
            </h1>
            <Badge tone={stateTone(job.state as JobState)}>{job.state}</Badge>
            {job.cancel_requested ? <Badge tone="warn">cancel requested</Badge> : null}
          </div>
          <p className="mt-1 font-mono text-[11px] text-faint">{job.id}</p>
          <p className="mt-1 text-[12px] text-muted">
            {job.target ?? "no target"} · started by {job.operator || "unknown"} ·{" "}
            {job.assessment_name ?? "no assessment"}
          </p>
        </div>
        {live ? (
          <Button variant="danger" loading={busy} disabled={job.cancel_requested}
            icon={<Ban className="size-4" aria-hidden="true" />} onClick={cancel}>
            Cancel run
          </Button>
        ) : null}
        {job.state === "failed" || job.state === "cancelled" ? (
          <Button variant="secondary" loading={busy}
            icon={<RotateCcw className="size-4" aria-hidden="true" />} onClick={requeue}
            title="Put this run back in the queue with the same parameters">
            Re-queue
          </Button>
        ) : null}
      </header>

      {error ? (
        <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
          {error}
        </p>
      ) : null}

      {job.error ? (
        <div role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
          <p className="font-medium">The run failed</p>
          <p className="mt-1 whitespace-pre-wrap break-words">{job.error}</p>
        </div>
      ) : null}

      <Card>
        <CardHeader title="Progress" description={job.progress_detail ?? "No progress note yet."} />
        <CardBody className="space-y-3">
          <div className="flex items-center gap-3">
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3">
              <div className="h-full rounded-full bg-accent transition-[width] duration-500"
                style={{ width: `${job.progress}%` }} />
            </div>
            <span className="font-mono text-[12px] text-ink">{job.progress}%</span>
          </div>
          <dl className="grid grid-cols-2 gap-3 text-[12px] sm:grid-cols-4">
            <Stat label="Created" value={formatDate(job.created_at)} />
            <Stat label="Started" value={formatDate(job.started_at)} />
            <Stat label="Finished" value={formatDate(job.finished_at)} />
            <Stat label="Duration" value={formatDuration(job.duration_ms)} />
            <Stat label="Steps" value={String(job.steps.length)} />
            <Stat label="Prompt tokens" value={String(usage.prompt)} />
            <Stat label="Completion tokens" value={String(usage.completion)} />
            <Stat label="Cost" value={`$${usage.cost.toFixed(4)}`} />
          </dl>
        </CardBody>
      </Card>

      <TrafficSummaryCard runId={job.id} title="HTTP traffic in this run" />

      <Card>
        <CardHeader title="Step trace" description="Each step is written by the run, with its own timing and cost." />
        <CardBody className="p-0">
          {job.steps.length === 0 ? (
            <p className="px-5 py-6 text-[13px] text-muted">
              {live ? "No step has been written yet." : "This run wrote no steps."}
            </p>
          ) : (
            <ol className="divide-y divide-line">
              {job.steps.map((step) => (
                <li key={step.id} className="px-5 py-3">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="font-mono text-[10px] text-faint">{String(step.index).padStart(2, "0")}</span>
                    <Badge tone={step.role === "verifier" ? "ok" : step.role === "planner" ? "blue" : "neutral"}>
                      {step.role}
                    </Badge>
                    <span className="text-[13px] text-ink">{step.name}</span>
                    <Badge tone={step.state === "ok" ? "ok" : step.state === "failed" ? "danger" : "warn"}>
                      {step.state}
                    </Badge>
                    <span className="ml-auto text-[11px] text-faint">{formatDuration(step.duration_ms)}</span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-3 text-[11px] text-muted">
                    {step.prompt_tokens || step.completion_tokens ? (
                      <span>{step.prompt_tokens} prompt · {step.completion_tokens} completion</span>
                    ) : null}
                    {step.cost_usd > 0 ? <span>${step.cost_usd.toFixed(4)}</span> : null}
                    <span>started {formatDate(step.started_at)}</span>
                  </div>
                  <details className="mt-1.5">
                    <summary className="cursor-pointer text-[11px] text-faint hover:text-ink">Detail</summary>
                    <pre className="mt-2 max-h-64 overflow-auto rounded-md border border-line bg-canvas-2 p-3 text-[11px] leading-5 text-muted">
{JSON.stringify(step.detail, null, 2)}
                    </pre>
                  </details>
                </li>
              ))}
            </ol>
          )}
        </CardBody>
      </Card>

      {Object.keys(job.result).length > 0 ? (
        <Card>
          <CardHeader title="Result" description="What the run recorded when it finished." />
          <CardBody>
            <pre className="max-h-72 overflow-auto rounded-md border border-line bg-canvas-2 p-3 text-[11px] leading-5 text-muted">
{JSON.stringify(job.result, null, 2)}
            </pre>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[10px] uppercase tracking-[0.08em] text-faint">{label}</dt>
      <dd className="mt-0.5 text-ink">{value}</dd>
    </div>
  );
}
