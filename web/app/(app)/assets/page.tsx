import type { Metadata } from "next";

import { AssetsView, type AssetsQuery } from "@/components/product/assets-view";
import { RetryPanel } from "@/components/product/retry";
import { serverApi } from "@/lib/api";
import type { AssetList, TargetList } from "@/lib/product";

export const metadata: Metadata = { title: "Targets & Assets" };
export const dynamic = "force-dynamic";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function first(value: string | string[] | undefined): string {
  return Array.isArray(value) ? (value[0] ?? "") : (value ?? "");
}

export default async function AssetsPage({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const query: AssetsQuery = {
    search: first(params.search),
    scope: first(params.scope),
    type: first(params.type),
    sort: first(params.sort) || "discovered_at",
    order: first(params.order) === "asc" ? "asc" : "desc",
    page: Math.max(1, Number(first(params.page)) || 1),
    pageSize: 25,
    tab: first(params.tab) === "graph" ? "graph" : "assets",
  };

  const api = new URLSearchParams();
  if (query.search) api.set("search", query.search);
  if (query.scope) api.set("scope", query.scope);
  if (query.type) api.set("type", query.type);
  api.set("sort", query.sort);
  api.set("order", query.order);
  api.set("page", String(query.page));
  api.set("page_size", String(query.pageSize));

  let list: AssetList | null = null;
  let targets: TargetList | null = null;
  try {
    [list, targets] = await Promise.all([
      serverApi<AssetList>(`/api/assets?${api.toString()}`),
      serverApi<TargetList>("/api/targets?page_size=100"),
    ]);
  } catch {
    list = null;
  }

  return (
    <section aria-labelledby="assets-title" className="space-y-5">
      <div>
        <h1 id="assets-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
          Targets &amp; Assets
        </h1>
        <p className="mt-1 max-w-2xl text-[13px] text-muted">
          Authorized scope and everything discovery has mapped inside it.
        </p>
      </div>

      {!list ? (
        <RetryPanel
          title="Targets and assets could not load"
          description="The ARTEX API did not answer. Start the backend, then retry."
        />
      ) : (
        <>
          <div className="panel px-4 py-3">
            <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-faint">
              Authorized targets
            </h2>
            {targets && targets.items.length > 0 ? (
              <ul className="flex flex-wrap gap-2">
                {targets.items.map((target) => (
                  <li key={target.id}>
                    <a href={`/assets/${target.id}`}
                      className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-2 px-2.5 py-1 text-[12px] text-ink hover:border-line-strong">
                      <span className="font-mono">{target.value}</span>
                      <span className="text-[10px] uppercase tracking-wide text-faint">
                        {target.scope_status}
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[12px] text-muted">
                No authorized targets yet. Start an assessment from the Overview page.
              </p>
            )}
          </div>
          <AssetsView list={list} query={query} />
        </>
      )}
    </section>
  );
}
