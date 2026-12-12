"use client";

import { Download, FilePlus2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { useToast } from "@/components/ui/toast";
import { ApiFieldsError, clientSend, downloadHref } from "@/lib/phase4";
import { formatDate, type ReportItem } from "@/lib/product";

export function ReportsView({
  reports,
  targets,
  isOperator,
}: {
  reports: ReportItem[];
  targets: Array<{ assessment_id: string; value: string; name: string }>;
  isOperator: boolean;
}) {
  const router = useRouter();
  const { push } = useToast();
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState(targets[0]?.assessment_id ?? "");
  const [type, setType] = useState("access_control");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function generate(event: React.FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      const created = await clientSend<ReportItem>("/api/reports/generate", "POST", {
        assessment_id: target,
        type,
      });
      setOpen(false);
      push(`Report generated for ${created.target || "the assessment"}.`, "success");
      router.refresh();
    } catch (err) {
      setError(
        err instanceof ApiFieldsError
          ? err.message
          : "The report could not be generated. Check the API and try again.",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12px] text-muted">
          {reports.length === 0 ? "No stored reports." : `${reports.length} stored report${reports.length === 1 ? "" : "s"}.`}
        </p>
        <div className="flex flex-col items-end gap-1">
          <Button variant="primary" disabled={!isOperator || targets.length === 0}
            title={
              !isOperator
                ? "Only an operator can generate a report"
                : targets.length === 0
                  ? "There is no assessment to report on yet"
                  : undefined
            }
            icon={<FilePlus2 className="size-4" aria-hidden="true" />}
            onClick={() => { setError(null); setOpen(true); }}>
            Generate report
          </Button>
          {!isOperator ? (
            <span className="text-[11px] text-muted">Only an operator can generate a report.</span>
          ) : targets.length === 0 ? (
            <span className="text-[11px] text-muted">Create an assessment first.</span>
          ) : null}
        </div>
      </div>

      <div className="panel overflow-hidden">
        {reports.length === 0 ? (
          <EmptyState
            title="No reports generated yet"
            description="A report record is written only when an operator generates one. The list is not derived from findings."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table w-full min-w-[780px] text-left text-[13px]">
              <caption className="sr-only">Stored reports</caption>
              <thead>
                <tr className="border-b border-line">
                  <th scope="col" className="px-4 py-2.5">Type</th>
                  <th scope="col" className="px-4 py-2.5">Target</th>
                  <th scope="col" className="px-4 py-2.5">Generated</th>
                  <th scope="col" className="px-4 py-2.5">By</th>
                  <th scope="col" className="px-4 py-2.5">Format</th>
                  <th scope="col" className="px-4 py-2.5 text-right">Download</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((report) => (
                  <tr key={report.id} className="border-b border-line/70 last:border-0 hover:bg-surface-2/60">
                    <td className="px-4 py-2.5">
                      <Badge tone="blue">{report.type.replaceAll("_", " ")}</Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="block max-w-[260px] truncate font-mono text-ink">{report.target ?? "—"}</span>
                      <span className="block truncate text-[11px] text-faint">{report.assessment_name}</span>
                    </td>
                    <td className="px-4 py-2.5 text-muted">{formatDate(report.created_at)}</td>
                    <td className="px-4 py-2.5 text-muted">{report.generated_by ?? "—"}</td>
                    <td className="px-4 py-2.5 text-muted">{report.format}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex justify-end gap-1.5">
                        <a href={downloadHref(report.download_url)}
                          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface-2 px-3 text-[13px] text-ink hover:bg-surface-3">
                          <Download className="size-3.5" aria-hidden="true" />HTML
                        </a>
                        <a href={downloadHref(report.json_url)}
                          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface-2 px-3 text-[13px] text-ink hover:bg-surface-3">
                          <Download className="size-3.5" aria-hidden="true" />JSON
                        </a>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="Generate a report"
        description="Builds the report from stored findings and writes a stored record. Downloads serve that record."
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" loading={pending} disabled={!target} onClick={generate}>
              {pending ? "Generating…" : "Generate"}
            </Button>
          </>
        }>
        <form onSubmit={generate} className="space-y-3.5">
          <Select label="Target" value={target} onChange={(event) => setTarget(event.target.value)}
            options={targets.map((t) => ({
              value: t.assessment_id,
              label: `${t.value} · ${t.name}`,
            }))} />
          <Select label="Report type" value={type} onChange={(event) => setType(event.target.value)}
            options={[{ value: "access_control", label: "Access-control exposure" }]} />
          {pending ? (
            <p role="status" className="flex items-center gap-2 text-[12px] text-muted">
              <span aria-hidden="true" className="size-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
              Building the report from stored findings…
            </p>
          ) : null}
          {error ? (
            <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
              {error}
            </p>
          ) : null}
        </form>
      </Modal>
    </div>
  );
}
