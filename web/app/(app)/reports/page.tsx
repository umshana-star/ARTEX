import type { Metadata } from "next";

import { ReportsView } from "@/components/product/reports-view";
import { RetryPanel } from "@/components/product/retry";
import { getMe, serverApi } from "@/lib/api";
import type { ReportItem, TargetList } from "@/lib/product";

export const metadata: Metadata = { title: "Reports" };
export const dynamic = "force-dynamic";

export default async function ReportsPage() {
  try {
    const [reports, targets, me] = await Promise.all([
      serverApi<{ items: ReportItem[]; total: number }>("/api/reports"),
      serverApi<TargetList>("/api/targets?page_size=100"),
      getMe(),
    ]);
    return (
      <section aria-labelledby="reports-title" className="space-y-4">
        <header>
          <h1 id="reports-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Reports
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            Stored report records. Each download serves the content captured when the report was generated.
          </p>
        </header>
        <ReportsView
          reports={reports.items}
          targets={targets.items.map((t) => ({
            assessment_id: t.assessment_id,
            value: t.value,
            name: t.assessment_name,
          }))}
          isOperator={me.is_operator}
        />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Reports</h1>
        <RetryPanel title="Reports could not load"
          description="The ARTEX API did not answer. Start the backend, then retry." />
      </section>
    );
  }
}
