"use client";

import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";

import { AssetGraph } from "@/components/product/asset-graph";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/cn";
import {
  clientGet,
  formatDate,
  type AssetList,
  type GraphData,
} from "@/lib/product";

export type AssetsQuery = {
  search: string;
  scope: string;
  type: string;
  sort: string;
  order: "asc" | "desc";
  page: number;
  pageSize: number;
  tab: "assets" | "graph";
};

const SCOPE_TONE = {
  in_scope: "ok",
  out_of_scope: "danger",
  unknown: "offline",
} as const;

export function AssetsView({ list, query }: { list: AssetList; query: AssetsQuery }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [tab, setTab] = useState<"assets" | "graph">(query.tab);
  const [search, setSearch] = useState(query.search);
  const [graph, setGraph] = useState<GraphData | null>(null);
  const [graphError, setGraphError] = useState<string | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);

  function go(next: Partial<AssetsQuery>) {
    const merged = { ...query, ...next };
    const params = new URLSearchParams();
    if (merged.search) params.set("search", merged.search);
    if (merged.scope) params.set("scope", merged.scope);
    if (merged.type) params.set("type", merged.type);
    if (merged.sort !== "discovered_at") params.set("sort", merged.sort);
    if (merged.order !== "desc") params.set("order", merged.order);
    if (merged.page > 1) params.set("page", String(merged.page));
    if (merged.tab === "graph") params.set("tab", "graph");
    start(() => router.push(`/assets?${params.toString()}`));
  }

  function sortBy(key: string) {
    if (query.sort === key) {
      go({ sort: key, order: query.order === "asc" ? "desc" : "asc", page: 1 });
    } else {
      go({ sort: key, order: "desc", page: 1 });
    }
  }

  async function loadGraph() {
    setGraphLoading(true);
    setGraphError(null);
    try {
      setGraph(await clientGet<GraphData>("/api/assets/graph"));
    } catch (error) {
      setGraphError(error instanceof Error ? error.message : "Could not load the graph.");
    } finally {
      setGraphLoading(false);
    }
  }

  useEffect(() => {
    if (tab === "graph" && !graph && !graphLoading) void loadGraph();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  const totalPages = Math.max(1, Math.ceil(list.total / list.page_size));

  return (
    <div className="space-y-4">
      <div className="flex gap-1 border-b border-line" role="tablist" aria-label="Targets and assets views">
        {(["assets", "graph"] as const).map((key) => (
          <button key={key} role="tab" aria-selected={tab === key} type="button"
            onClick={() => { setTab(key); go({ tab: key }); }}
            className={cn("-mb-px border-b-2 px-3 py-2 text-[13px] capitalize transition-colors",
              tab === key ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink")}>
            {key === "assets" ? "Assets" : "Graph"}
          </button>
        ))}
      </div>

      {tab === "assets" ? (
        <div className="space-y-3">
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => { e.preventDefault(); go({ search: search.trim(), page: 1 }); }}
          >
            <div className="min-w-[200px] flex-1">
              <Input label="Search assets" placeholder="host, endpoint, kind"
                value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <div className="w-[160px]">
              <Select label="Scope" value={query.scope}
                onChange={(e) => go({ scope: e.target.value, page: 1 })}
                options={[
                  { value: "", label: "All scopes" },
                  { value: "in_scope", label: "In scope" },
                  { value: "out_of_scope", label: "Out of scope" },
                  { value: "unknown", label: "Unknown" },
                ]} />
            </div>
            <Button type="submit" variant="secondary" loading={pending}>Apply</Button>
          </form>

          <div className="panel overflow-hidden">
            {list.items.length === 0 ? (
              <EmptyState
                title={query.search || query.scope || query.type ? "No assets match these filters" : "No assets yet"}
                description="Assets are stored by authorized discovery runs. No placeholder rows are shown."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="data-table w-full min-w-[720px] text-left text-[13px]">
                  <caption className="sr-only">Discovered assets</caption>
                  <thead>
                    <tr className="border-b border-line">
                      <SortHeader label="Asset" active={query.sort === "value"} order={query.order}
                        onClick={() => sortBy("value")} />
                      <SortHeader label="Kind" active={query.sort === "kind"} order={query.order}
                        onClick={() => sortBy("kind")} />
                      <th scope="col" className="px-4 py-2.5">Scope</th>
                      <th scope="col" className="px-4 py-2.5">Confidence</th>
                      <SortHeader label="Findings" active={query.sort === "findings"} order={query.order}
                        onClick={() => sortBy("findings")} align="right" />
                      <SortHeader label="Discovered" active={query.sort === "discovered_at"} order={query.order}
                        onClick={() => sortBy("discovered_at")} />
                    </tr>
                  </thead>
                  <tbody>
                    {list.items.map((asset) => (
                      <tr key={asset.id} className="border-b border-line/70 last:border-0 hover:bg-surface-2/60">
                        <td className="max-w-[280px] px-4 py-2.5">
                          <a href={`/assets/asset/${asset.id}`} className="block truncate text-ink hover:text-accent">
                            {asset.value}
                          </a>
                          <span className="text-[11px] text-faint">{asset.target ?? "no target"}</span>
                        </td>
                        <td className="px-4 py-2.5 text-muted">{asset.kind}</td>
                        <td className="px-4 py-2.5">
                          <Badge tone={SCOPE_TONE[asset.scope_status] ?? "neutral"}>
                            {asset.scope_status.replaceAll("_", " ")}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5 text-muted">{asset.confidence}</td>
                        <td className="px-4 py-2.5 text-right font-mono text-ink">{asset.findings_count}</td>
                        <td className="px-4 py-2.5 text-muted">{formatDate(asset.discovered_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-muted">
            <span>
              {list.total === 0 ? "0 assets" : `${(list.page - 1) * list.page_size + 1}–${Math.min(list.page * list.page_size, list.total)} of ${list.total}`}
            </span>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="secondary" disabled={list.page <= 1 || pending}
                onClick={() => go({ page: list.page - 1 })}>Previous</Button>
              <span>Page {list.page} of {totalPages}</span>
              <Button size="sm" variant="secondary" disabled={list.page >= totalPages || pending}
                onClick={() => go({ page: list.page + 1 })}>Next</Button>
            </div>
          </div>
        </div>
      ) : (
        <div className="panel p-4">
          {graphLoading ? (
            <Skeleton lines={8} />
          ) : graphError ? (
            <ErrorState title="Graph could not load" description={graphError}
              action={<Button size="sm" onClick={loadGraph}>Retry</Button>} />
          ) : graph ? (
            <AssetGraph data={graph} />
          ) : (
            <Skeleton lines={6} />
          )}
        </div>
      )}
    </div>
  );
}

function SortHeader({
  label, active, order, onClick, align,
}: {
  label: string;
  active: boolean;
  order: "asc" | "desc";
  onClick: () => void;
  align?: "right";
}) {
  return (
    <th scope="col" aria-sort={active ? (order === "asc" ? "ascending" : "descending") : "none"}
      className={cn("px-4 py-2.5", align === "right" && "text-right")}>
      <button type="button" onClick={onClick}
        className="inline-flex items-center gap-1 rounded text-inherit hover:text-ink">
        {label}
        {active ? (order === "asc" ? <ArrowUp className="size-3" aria-hidden="true" /> : <ArrowDown className="size-3" aria-hidden="true" />)
          : <ChevronsUpDown className="size-3 opacity-50" aria-hidden="true" />}
      </button>
    </th>
  );
}
