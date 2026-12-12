import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { RetryPanel } from "@/components/product/retry";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ApiError, serverApi } from "@/lib/api";
import { formatDate, type TargetDetail } from "@/lib/product";

export const dynamic = "force-dynamic";

type Params = Promise<{ targetId: string }>;

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { targetId } = await params;
  return { title: `Target ${targetId.slice(0, 8)}` };
}

const SCOPE_TONE = {
  authorized: "ok",
  expired: "warn",
  draft: "neutral",
} as const;

export default async function TargetDetailPage({ params }: { params: Params }) {
  const { targetId } = await params;
  let target: TargetDetail | null = null;
  try {
    target = await serverApi<TargetDetail>(`/api/targets/${targetId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
  }

  if (!target) {
    return (
      <section className="space-y-4">
        <a href="/assets" className="text-[12px] text-muted hover:text-ink">← Targets &amp; Assets</a>
        <RetryPanel title="Target could not load" description="The API did not answer." />
      </section>
    );
  }

  const auth = target.authorization;

  return (
    <section className="space-y-5">
      <a href="/assets" className="inline-block text-[12px] text-muted hover:text-ink">
        ← Targets &amp; Assets
      </a>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="truncate font-mono text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            {target.value}
          </h1>
          <p className="mt-1 text-[13px] text-muted">
            {target.kind} · {target.assessment_name}
          </p>
        </div>
        <Badge tone={SCOPE_TONE[target.scope_status] ?? "neutral"}>{target.scope_status}</Badge>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Scope" description="Target allowlist entry." />
          <CardBody>
            <dl className="space-y-2 text-[13px]">
              <Row label="Target" value={<span className="font-mono">{target.value}</span>} />
              <Row label="Kind" value={target.kind} />
              <Row label="Status" value={target.scope_status} />
              <Row label="Last activity" value={formatDate(target.last_activity)} />
            </dl>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Authorization record" />
          <CardBody>
            {auth ? (
              <dl className="space-y-2 text-[13px]">
                <Row label="Approved by" value={auth.approved_by} />
                <Row label="Approved at" value={formatDate(auth.approved_at)} />
                <Row label="Intensity" value={auth.intensity} />
                <Row label="Expires" value={formatDate(auth.expires_at)} />
                <Row label="Scope hash" value={<span className="font-mono text-[11px]">{auth.scope_hash.slice(0, 16)}…</span>} />
              </dl>
            ) : (
              <EmptyState title="Not authorized"
                description="This assessment is still a draft. The operator must authorize it before any run." />
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title={`Assets (${target.assets.length})`}
          description="Stored by discovery runs inside this assessment." />
        <CardBody className="p-0">
          {target.assets.length > 0 ? (
            <ul className="divide-y divide-line">
              {target.assets.map((asset) => (
                <li key={asset.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3">
                  <a href={`/assets/asset/${asset.id}`} className="min-w-0 flex-1 truncate font-mono text-[13px] text-ink hover:text-accent">
                    {asset.value}
                  </a>
                  <span className="text-[11px] text-faint">{asset.kind}</span>
                  <Badge tone={asset.scope_status === "in_scope" ? "ok" : asset.scope_status === "out_of_scope" ? "danger" : "offline"}>
                    {asset.scope_status.replaceAll("_", " ")}
                  </Badge>
                  <span className="text-[11px] text-muted">{asset.findings_count} findings</span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No assets stored"
              description="Run authorized discovery for this assessment to populate assets." />
          )}
        </CardBody>
      </Card>
    </section>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right text-ink">{value}</dd>
    </div>
  );
}
