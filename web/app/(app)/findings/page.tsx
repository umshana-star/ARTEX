import type { Metadata } from "next";

import { FindingsView } from "@/components/product/findings-view";
import { RetryPanel } from "@/components/product/retry";
import { serverApi } from "@/lib/api";
import type { AssetList, FindingsPage, TargetList } from "@/lib/product";

export const metadata: Metadata = { title: "Findings" };
export const dynamic = "force-dynamic";

type Search = Promise<{
  search?: string;
  severity?: string;
  status?: string;
  target?: string;
  asset?: string;
  sort?: string;
  order?: string;
  page?: string;
}>;

export default async function FindingsPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const page = Math.max(1, Number(sp.page ?? 1) || 1);
  const query = {
    search: sp.search ?? "",
    severity: sp.severity ?? "",
    status: sp.status ?? "",
    assessmentId: sp.target ?? "",
    assetId: sp.asset ?? "",
    sort: sp.sort ?? "discovered_at",
    order: sp.order === "asc" ? ("asc" as const) : ("desc" as const),
    page,
  };

  const params: Record<string, string | number> = { page, page_size: 25 };
  if (query.search) params.search = query.search;
  if (query.severity) params.severity = query.severity;
  if (query.status) params.status = query.status;
  if (query.assessmentId) params.assessment_id = query.assessmentId;
  if (query.assetId) params.asset_id = query.assetId;
  if (query.sort) params.sort = query.sort;
  params.order = query.order;

  const qs = new URLSearchParams(
    Object.entries(params).map(([key, value]) => [key, String(value)]),
  ).toString();

  try {
    const [list, targets, assets] = await Promise.all([
      serverApi<FindingsPage>(`/api/findings?${qs}`),
      serverApi<TargetList>("/api/targets?page_size=100"),
      serverApi<AssetList>("/api/assets?page_size=100"),
    ]);

    return (
      <section aria-labelledby="findings-title" className="space-y-4">
        <header>
          <h1 id="findings-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Findings
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            Evidence-backed findings. Verification is a human decision, separate from engine confidence.
          </p>
        </header>
        <FindingsView
          list={list}
          query={query}
          targets={targets.items.map((t) => ({
            assessment_id: t.assessment_id,
            value: t.value,
            assessment_name: t.assessment_name,
          }))}
          assets={assets.items.map((a) => ({ id: a.id, value: a.value }))}
        />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Findings</h1>
        <RetryPanel
          title="Findings could not load"
          description="The ARTEX API did not answer. Start the backend, then retry."
        />
      </section>
    );
  }
}
