import type { Metadata } from "next";

import { AgentsView } from "@/components/product/agents-view";
import { RetryPanel } from "@/components/product/retry";
import { serverApi } from "@/lib/api";
import type { WorkerList } from "@/lib/phase5";

export const metadata: Metadata = { title: "Agents" };
export const dynamic = "force-dynamic";

export default async function AgentsPage() {
  try {
    const workers = await serverApi<WorkerList>("/api/workers");
    return (
      <section aria-labelledby="agents-title" className="space-y-4">
        <header>
          <h1 id="agents-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Agents
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            The worker registry written by the run queue. It updates by polling every 3 seconds and
            marks a silent worker offline.
          </p>
        </header>
        <AgentsView initial={workers} />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Agents</h1>
        <RetryPanel title="The worker registry could not load"
          description="The ARTEX API did not answer. Start the backend, then retry." />
      </section>
    );
  }
}
