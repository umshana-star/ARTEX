import type { Metadata } from "next";

import { ActivityView } from "@/components/product/activity-view";
import { RetryPanel } from "@/components/product/retry";
import { serverApi } from "@/lib/api";
import type { ActivityPage } from "@/lib/product";

export const metadata: Metadata = { title: "Activity & Audit" };
export const dynamic = "force-dynamic";

type Search = Promise<{
  actor?: string;
  action?: string;
  decision?: string;
  from?: string;
  to?: string;
  page?: string;
}>;

export default async function ActivityPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const pageNumber = Math.max(1, Number(sp.page ?? 1) || 1);
  const query = {
    actor: sp.actor ?? "",
    action: sp.action ?? "",
    decision: sp.decision === "allow" || sp.decision === "deny" ? sp.decision : "",
    from: sp.from ?? "",
    to: sp.to ?? "",
    page: pageNumber,
  };

  const params = new URLSearchParams({ page: String(pageNumber), page_size: "25" });
  if (query.actor) params.set("actor", query.actor);
  if (query.action) params.set("action", query.action);
  if (query.decision) params.set("decision", query.decision);
  if (query.from) params.set("date_from", query.from);
  if (query.to) params.set("date_to", query.to);

  try {
    const page = await serverApi<ActivityPage>(`/api/activity?${params.toString()}`);
    return (
      <section aria-labelledby="activity-title" className="space-y-4">
        <header>
          <h1 id="activity-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Activity &amp; Audit
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            Append-only record, newest first. Filter by actor, action or date range, and open the raw record.
          </p>
        </header>
        <ActivityView page={page} query={query} />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Activity &amp; Audit</h1>
        <RetryPanel title="Activity could not load"
          description="The ARTEX API did not answer. Start the backend, then retry." />
      </section>
    );
  }
}
