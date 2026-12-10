import type { Metadata } from "next";

import { Card, CardBody, CardHeader, StatCard } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { NewAssessmentButton } from "@/components/product/new-assessment";
import { RetryPanel } from "@/components/product/retry";
import { serverApi } from "@/lib/api";
import {
  formatDate,
  SEVERITY_COLOR,
  SEVERITY_ORDER,
  type Overview,
} from "@/lib/product";

export const metadata: Metadata = { title: "Overview" };
export const dynamic = "force-dynamic";

function severityRows(overview: Overview) {
  const total = overview.findings_total || 0;
  return SEVERITY_ORDER.map((level) => {
    const count = overview.findings_by_severity[level] ?? 0;
    return { level, count, pct: total > 0 ? Math.round((count / total) * 100) : 0 };
  });
}

export default async function OverviewPage() {
  let overview: Overview | null = null;
  let failed = false;
  try {
    overview = await serverApi<Overview>("/api/overview");
  } catch {
    failed = true;
  }

  if (failed || !overview) {
    return (
      <section className="space-y-5">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Overview</h1>
        <RetryPanel
          title="Overview could not load"
          description="The ARTEX API did not answer. Start the backend, then retry."
        />
      </section>
    );
  }

  const rows = severityRows(overview);
  const hasFindings = overview.findings_total > 0;

  return (
    <section aria-labelledby="overview-title" className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 id="overview-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Overview
          </h1>
          <p className="mt-1 text-[13px] text-muted">
            Authorized scope, discovered assets and evidence-backed findings.
          </p>
        </div>
        <NewAssessmentButton />
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Authorized targets" value={overview.authorized_targets}
          hint="Targets under a signed authorization" />
        <StatCard label="Discovered assets" value={overview.assets}
          hint="Stored from discovery runs" />
        <StatCard label="Findings" value={overview.findings_total}
          hint={`${overview.findings_verified} verified · ${overview.findings_unverified} unverified`} />
        <StatCard label="Runs" value={overview.runs_active}
          hint={`${overview.runs_active} active · ${overview.runs_completed} completed`} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Findings by severity"
            description="Every finding carries evidence references. Severity is not proof."
          />
          <CardBody>
            {hasFindings ? (
              <ul className="space-y-3">
                {rows.map((row) => (
                  <li key={row.level} className="grid grid-cols-[76px_1fr_48px] items-center gap-3">
                    <span className="text-[12px] capitalize text-muted">{row.level}</span>
                    <div className="h-2 overflow-hidden rounded-full bg-surface-3"
                      role="img" aria-label={`${row.level}: ${row.count} findings`}>
                      <div className="h-full rounded-full"
                        style={{ width: `${row.pct}%`, background: SEVERITY_COLOR[row.level] }} />
                    </div>
                    <span className="text-right font-mono text-[13px] text-ink">{row.count}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                title="No findings yet"
                description="Findings appear here after an authorized discovery run or source analysis stores them."
              />
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="System health" />
          <CardBody className="space-y-3">
            <HealthRow label="Database" ok={overview.health.database === "ok"}
              value={overview.health.database === "ok" ? "Reachable" : "Unreachable"} />
            <HealthRow label="Disk" ok={overview.health.disk_writable}
              value={overview.health.disk_writable ? "Writable" : "Read-only"} />
            <HealthRow label="AI providers" ok={overview.health.ai_providers_configured}
              value={overview.health.ai_providers_configured ? "Configured" : "Not configured"} />
            <div className="flex items-center justify-between border-t border-line pt-3 text-[12px]">
              <span className="text-muted">AI mode</span>
              <Badge tone={overview.health.ai_mode === "offline" ? "neutral" : "violet"}>
                {overview.health.ai_mode}
              </Badge>
            </div>
            <p className="text-[11px] text-faint">
              No provider keys are shown. Values come from server configuration only.
            </p>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Recent activity" description="Newest audit entries first." />
        <CardBody className="p-0">
          {overview.recent_activity.length > 0 ? (
            <ul className="divide-y divide-line">
              {overview.recent_activity.map((event) => (
                <li key={event.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3">
                  <Badge tone={event.decision === "allow" ? "ok" : "danger"}>
                    {event.decision}
                  </Badge>
                  <span className="text-[13px] text-ink">{event.action.replaceAll("_", " ")}</span>
                  <span className="text-[12px] text-muted">{event.actor}</span>
                  <span className="ml-auto text-[11px] text-faint">
                    {formatDate(event.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No activity yet"
              description="Audit entries appear when an operator creates or authorizes an assessment." />
          )}
        </CardBody>
      </Card>
    </section>
  );
}

function HealthRow({ label, ok, value }: { label: string; ok: boolean; value: string }) {
  return (
    <div className="flex items-center justify-between text-[13px]">
      <span className="text-muted">{label}</span>
      <span className="inline-flex items-center gap-1.5 text-ink">
        <span aria-hidden="true" className="size-1.5 rounded-full"
          style={{ background: ok ? "var(--ok)" : "var(--danger)" }} />
        {value}
      </span>
    </div>
  );
}
