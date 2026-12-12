import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { RequestRetest, VerificationActions } from "@/components/product/finding-actions";
import { RetryPanel } from "@/components/product/retry";
import { Badge, SeverityBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ApiError, getMe, serverApi } from "@/lib/api";
import type { FindingDetail } from "@/lib/phase4";
import { formatDate } from "@/lib/product";

export const dynamic = "force-dynamic";

type Params = Promise<{ findingId: string }>;

const STATUS_TONE = { confirmed: "ok", rejected: "danger", unverified: "neutral" } as const;

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { findingId } = await params;
  return { title: `Finding ${findingId.slice(0, 8)}` };
}

export default async function FindingDetailPage({ params }: { params: Params }) {
  const { findingId } = await params;
  let finding: FindingDetail | null = null;
  try {
    finding = await serverApi<FindingDetail>(`/api/findings/${findingId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
  }

  if (!finding) {
    return (
      <section className="space-y-4">
        <a href="/findings" className="text-[12px] text-muted hover:text-ink">← Findings</a>
        <RetryPanel title="Finding could not load" description="The API did not answer." />
      </section>
    );
  }

  const me = await getMe();

  return (
    <section className="space-y-5">
      <a href="/findings" className="inline-block text-[12px] text-muted hover:text-ink">← Findings</a>

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">{finding.title}</h1>
          <p className="mt-1 text-[13px] text-muted">
            {finding.engine.replaceAll("_", " ")} · {finding.target ?? finding.scope_ref}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={finding.severity} />
          <Badge tone={STATUS_TONE[finding.verification_status] ?? "neutral"}>
            {finding.verification_status}
          </Badge>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader title="Description" />
            <CardBody>
              <p className="whitespace-pre-wrap text-[13px] text-ink">{finding.description || "No description stored."}</p>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Remediation" />
            <CardBody>
              <p className="whitespace-pre-wrap text-[13px] text-ink">{finding.remediation || "No remediation stored."}</p>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title={`Evidence (${finding.evidence.length})`}
              description="Stored references. Hashes prove the record did not change." />
            <CardBody className="p-0">
              {finding.evidence.length === 0 ? (
                <EmptyState title="No evidence stored" description="This finding has no evidence record." />
              ) : (
                <ul className="divide-y divide-line">
                  {finding.evidence.map((e) => (
                    <li key={e.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3">
                      <Badge tone={e.redacted ? "warn" : "neutral"}>{e.kind}</Badge>
                      <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{e.summary || e.kind}</span>
                      <span className="font-mono text-[11px] text-faint">{e.sha256.slice(0, 16)}…</span>
                      <span className="text-[11px] text-faint">{formatDate(e.created_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Affected asset" />
            <CardBody className="space-y-2 text-[13px]">
              {finding.asset_id ? (
                <a href={`/assets/asset/${finding.asset_id}`}
                  className="block break-all font-mono text-ink hover:text-accent">
                  {finding.asset_value ?? finding.asset_id}
                </a>
              ) : (
                <p className="text-muted">No asset is linked to this finding.</p>
              )}
              <Row label="Scope ref" value={<span className="font-mono text-[11px]">{finding.scope_ref}</span>} />
              <Row label="Engine" value={finding.engine} />
              <Row label="Confidence" value={finding.confidence} />
              <Row label="Discovered" value={formatDate(finding.discovered_at)} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Verification" />
            <CardBody className="space-y-3">
              <Row label="Status" value={
                <Badge tone={STATUS_TONE[finding.verification_status] ?? "neutral"}>
                  {finding.verification_status}
                </Badge>
              } />
              <Row label="Set by" value={finding.verified_by || "—"} />
              <Row label="Set at" value={formatDate(finding.verified_at)} />
              <VerificationActions findingId={finding.id} status={finding.verification_status}
                isOperator={me.is_operator} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader title={`Retests (${finding.retests.length})`}
              action={<RequestRetest findingId={finding.id} isOperator={me.is_operator} />} />
            <CardBody className="p-0">
              {finding.retests.length === 0 ? (
                <EmptyState title="No retests" description="Request a retest to record a new attempt." />
              ) : (
                <ul className="divide-y divide-line">
                  {finding.retests.map((r) => (
                    <li key={r.id} className="space-y-1 px-5 py-3">
                      <div className="flex items-center justify-between gap-2">
                        <Badge tone={r.result === "pending" ? "warn" : r.result === "fail" ? "danger" : "ok"}>
                          {r.result}
                        </Badge>
                        <span className="text-[11px] text-faint">{formatDate(r.requested_at)}</span>
                      </div>
                      <p className="text-[12px] text-muted">{r.requested_by}</p>
                      {r.note ? <p className="text-[13px] text-ink">{r.note}</p> : null}
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </section>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <span className="text-muted">{label}</span>
      <span className="text-right text-ink">{value}</span>
    </div>
  );
}
