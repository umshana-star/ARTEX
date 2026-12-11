import type { Metadata } from "next";

import { OperationsView } from "@/components/product/operations-view";
import { RetryPanel } from "@/components/product/retry";
import { serverApi } from "@/lib/api";
import type { JobItem } from "@/lib/phase5";

export const metadata: Metadata = { title: "Operations" };
export const dynamic = "force-dynamic";

export default async function OperationsPage() {
  try {
    const body = await serverApi<{ items: JobItem[]; total: number }>("/api/jobs?page_size=50");
    return (
      <section aria-labelledby="operations-title" className="space-y-4">
        <header>
          <h1 id="operations-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Operations
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            Every run, synchronous or background. Progress and duration come from the job row.
            Cancel stops a queued run at once and asks a running one to stop at its next checkpoint.
          </p>
        </header>
        <OperationsView initial={body.items} total={body.total} />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Operations</h1>
        <RetryPanel title="Runs could not load"
          description="The ARTEX API did not answer. Start the backend, then retry." />
      </section>
    );
  }
}
