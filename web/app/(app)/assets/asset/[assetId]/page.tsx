import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { RetryPanel } from "@/components/product/retry";
import { TrafficSummaryCard } from "@/components/product/traffic-summary";
import { Badge, SeverityBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ApiError, serverApi } from "@/lib/api";
import { formatDate, type AssetDetail } from "@/lib/product";

export const dynamic = "force-dynamic";

type Params = Promise<{ assetId: string }>;

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { assetId } = await params;
  return { title: `Asset ${assetId.slice(0, 8)}` };
}

export default async function AssetDetailPage({ params }: { params: Params }) {
  const { assetId } = await params;
  let asset: AssetDetail | null = null;
  try {
    asset = await serverApi<AssetDetail>(`/api/assets/${assetId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
  }

  if (!asset) {
    return (
      <section className="space-y-4">
        <a href="/assets" className="text-[12px] text-muted hover:text-ink">← Targets &amp; Assets</a>
        <RetryPanel title="Asset could not load" description="The API did not answer." />
      </section>
    );
  }

  return (
    <section className="space-y-5">
      <a href="/assets" className="inline-block text-[12px] text-muted hover:text-ink">
        ← Targets &amp; Assets
      </a>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="break-all font-mono text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            {asset.value}
          </h1>
          <p className="mt-1 text-[13px] text-muted">
            {asset.kind} · {asset.target ?? "no target"}
          </p>
        </div>
        <Badge tone={asset.scope_status === "in_scope" ? "ok" : asset.scope_status === "out_of_scope" ? "danger" : "offline"}>
          {asset.scope_status.replaceAll("_", " ")}
        </Badge>
      </div>

      <TrafficSummaryCard target={asset.target ?? undefined}
        title="HTTP traffic for this target" />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader title="Details" />
          <CardBody>
            <dl className="space-y-2 text-[13px]">
              <Row label="Scope reference" value={<span className="font-mono text-[11px]">{asset.scope_ref || "—"}</span>} />
              <Row label="Confidence" value={asset.confidence} />
              <Row label="Discovered" value={formatDate(asset.discovered_at)} />
              <Row label="Findings" value={<span className="font-mono">{asset.findings_count}</span>} />
            </dl>
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Observed attributes"
            description="Stored with the asset. Empty means discovery recorded none." />
          <CardBody>
            {Object.keys(asset.attributes).length > 0 ? (
              <pre className="overflow-x-auto rounded-md border border-line bg-canvas-2 p-3 text-[12px] text-muted">
                {JSON.stringify(asset.attributes, null, 2)}
              </pre>
            ) : (
              <EmptyState title="No attributes stored" />
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Findings" />
        <CardBody className="p-0">
          {asset.findings.length > 0 ? (
            <ul className="divide-y divide-line">
              {asset.findings.map((finding) => (
                <li key={finding.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3">
                  <SeverityBadge severity={finding.severity} />
                  <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{finding.title}</span>
                  {finding.verified ? <Badge tone="ok">verified</Badge> : null}
                  <span className="text-[11px] text-faint">{finding.confidence}</span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No findings on this asset" />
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
