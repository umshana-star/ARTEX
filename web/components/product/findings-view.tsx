"use client";

import { ArrowDown, ArrowUp, ChevronsUpDown, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { Badge, SeverityBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";
import { cn } from "@/lib/cn";
import { formatDate, type FindingsPage } from "@/lib/product";

export type FindingsQuery = {
  search: string;
  severity: string;
  status: string;
  assessmentId: string;
  assetId: string;
  sort: string;
  order: "asc" | "desc";
  page: number;
};

const STATUS_TONE = {
  confirmed: "ok",
  rejected: "danger",
  unverified: "neutral",
} as const;

export function FindingsView({
  list,
  query,
  targets,
  assets,
}: {
  list: FindingsPage;
  query: FindingsQuery;
  targets: Array<{ assessment_id: string; value: string; assessment_name: string }>;
  assets: Array<{ id: string; value: string }>;
}) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [search, setSearch] = useState(query.search);

  function go(next: Partial<FindingsQuery>) {
    const merged = { ...query, ...next };
    const params = new URLSearchParams();
    if (merged.search) params.set("search", merged.search);
    if (merged.severity) params.set("severity", merged.severity);
    if (merged.status) params.set("status", merged.status);
    if (merged.assessmentId) params.set("target", merged.assessmentId);
    if (merged.assetId) params.set("asset", merged.assetId);
    if (merged.sort !== "discovered_at") params.set("sort", merged.sort);
    if (merged.order !== "desc") params.set("order", merged.order);
    if (merged.page > 1) params.set("page", String(merged.page));
    start(() => router.push(`/findings?${params.toString()}`));
  }

  function sortBy(key: string) {
    if (query.sort === key) {
      go({ sort: key, order: query.order === "asc" ? "desc" : "asc", page: 1 });
    } else {
      go({ sort: key, order: "desc", page: 1 });
    }
  }

  const totalPages = Math.max(1, Math.ceil(list.total / list.page_size));
  const filtered =
    query.search || query.severity || query.status || query.assessmentId || query.assetId;

  return (
    <div className="space-y-3">
      <form
        className="panel grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 xl:grid-cols-[minmax(200px,1.4fr)_repeat(4,minmax(130px,1fr))_auto]"
        onSubmit={(event) => {
          event.preventDefault();
          go({ search: search.trim(), page: 1 });
        }}
      >
        <Input
          label="Search"
          placeholder="title or engine"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <Select
          label="Severity"
          value={query.severity}
          onChange={(event) => go({ severity: event.target.value, page: 1 })}
          options={[
            { value: "", label: "All severities" },
            { value: "critical", label: "Critical" },
            { value: "high", label: "High" },
            { value: "medium", label: "Medium" },
            { value: "low", label: "Low" },
            { value: "info", label: "Info" },
          ]}
        />
        <Select
          label="Verification"
          value={query.status}
          onChange={(event) => go({ status: event.target.value, page: 1 })}
          options={[
            { value: "", label: "All statuses" },
            { value: "unverified", label: "Unverified" },
            { value: "confirmed", label: "Confirmed" },
            { value: "rejected", label: "Rejected" },
          ]}
        />
        <Select
          label="Target"
          value={query.assessmentId}
          onChange={(event) => go({ assessmentId: event.target.value, assetId: "", page: 1 })}
          options={[
            { value: "", label: "All targets" },
            ...targets.map((t) => ({ value: t.assessment_id, label: `${t.value} · ${t.assessment_name}` })),
          ]}
        />
        <Select
          label="Asset"
          value={query.assetId}
          onChange={(event) => go({ assetId: event.target.value, page: 1 })}
          options={[
            { value: "", label: "All assets" },
            ...assets.map((a) => ({ value: a.id, label: a.value })),
          ]}
        />
        <div className="flex items-end gap-2">
          <Button type="submit" variant="secondary" loading={pending}
            icon={<Search className="size-3.5" aria-hidden="true" />}>
            Apply
          </Button>
          {filtered ? (
            <Button variant="ghost" onClick={() => {
              setSearch("");
              go({ search: "", severity: "", status: "", assessmentId: "", assetId: "", page: 1 });
            }}>
              Clear
            </Button>
          ) : null}
        </div>
      </form>

      <div className="panel overflow-hidden">
        {list.items.length === 0 ? (
          <EmptyState
            title={filtered ? "No findings match these filters" : "No findings yet"}
            description="Findings are stored by authorized runs and source analysis. This list never shows sample rows."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table w-full min-w-[820px] text-left text-[13px]">
              <caption className="sr-only">Findings</caption>
              <thead>
                <tr className="border-b border-line">
                  <SortHeader label="Finding" active={query.sort === "title"} order={query.order}
                    onClick={() => sortBy("title")} />
                  <SortHeader label="Severity" active={query.sort === "severity"} order={query.order}
                    onClick={() => sortBy("severity")} />
                  <th scope="col" className="px-4 py-2.5">Verification</th>
                  <th scope="col" className="px-4 py-2.5">Confidence</th>
                  <th scope="col" className="px-4 py-2.5">Target</th>
                  <th scope="col" className="px-4 py-2.5">Engine</th>
                  <SortHeader label="Discovered" active={query.sort === "discovered_at"} order={query.order}
                    onClick={() => sortBy("discovered_at")} />
                </tr>
              </thead>
              <tbody>
                {list.items.map((finding) => (
                  <tr key={finding.id} className="border-b border-line/70 last:border-0 hover:bg-surface-2/60">
                    <td className="max-w-[320px] px-4 py-2.5">
                      <a href={`/findings/${finding.id}`} className="block truncate text-ink hover:text-accent">
                        {finding.title}
                      </a>
                      <span className="block truncate font-mono text-[11px] text-faint">
                        {finding.asset_value ?? finding.scope_ref}
                      </span>
                    </td>
                    <td className="px-4 py-2.5"><SeverityBadge severity={finding.severity} /></td>
                    <td className="px-4 py-2.5">
                      <Badge tone={STATUS_TONE[finding.verification_status] ?? "neutral"}>
                        {finding.verification_status}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5 text-muted">{finding.confidence}</td>
                    <td className="max-w-[200px] truncate px-4 py-2.5 text-muted">{finding.target ?? "—"}</td>
                    <td className="px-4 py-2.5 text-muted">{finding.engine.replaceAll("_", " ")}</td>
                    <td className="px-4 py-2.5 text-muted">{formatDate(finding.discovered_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-muted">
        <span>
          {list.total === 0
            ? "0 findings"
            : `${(list.page - 1) * list.page_size + 1}–${Math.min(list.page * list.page_size, list.total)} of ${list.total}`}
          {" · "}
          {String(list.summary.verified ?? 0)} verified · {String(list.summary.unverified ?? 0)} unverified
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
  );
}

function SortHeader({
  label, active, order, onClick,
}: {
  label: string;
  active: boolean;
  order: "asc" | "desc";
  onClick: () => void;
}) {
  return (
    <th scope="col" aria-sort={active ? (order === "asc" ? "ascending" : "descending") : "none"}
      className={cn("px-4 py-2.5")}>
      <button type="button" onClick={onClick}
        className="inline-flex items-center gap-1 rounded text-inherit hover:text-ink">
        {label}
        {active
          ? order === "asc"
            ? <ArrowUp className="size-3" aria-hidden="true" />
            : <ArrowDown className="size-3" aria-hidden="true" />
          : <ChevronsUpDown className="size-3 opacity-50" aria-hidden="true" />}
      </button>
    </th>
  );
}
