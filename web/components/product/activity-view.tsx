"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";
import type { ActivityPage } from "@/lib/product";
import { formatDate } from "@/lib/product";

export type ActivityQuery = {
  actor: string;
  action: string;
  decision: string;
  from: string;
  to: string;
  page: number;
};

export function ActivityView({ page, query }: { page: ActivityPage; query: ActivityQuery }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [draft, setDraft] = useState({
    actor: query.actor,
    action: query.action,
    decision: query.decision,
    from: query.from,
    to: query.to,
  });

  function go(next: Partial<ActivityQuery>) {
    const merged = { ...query, ...next };
    const params = new URLSearchParams();
    if (merged.actor) params.set("actor", merged.actor);
    if (merged.action) params.set("action", merged.action);
    if (merged.decision) params.set("decision", merged.decision);
    if (merged.from) params.set("from", merged.from);
    if (merged.to) params.set("to", merged.to);
    if (merged.page > 1) params.set("page", String(merged.page));
    start(() => router.push(`/activity?${params.toString()}`));
  }

  const totalPages = Math.max(1, Math.ceil(page.total / page.page_size));
  const filtered = query.actor || query.action || query.decision || query.from || query.to;

  return (
    <div className="space-y-3">
      <form className="panel grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 xl:grid-cols-[1fr_1fr_150px_150px_150px_auto]"
        onSubmit={(event) => {
          event.preventDefault();
          go({ ...draft, actor: draft.actor.trim(), action: draft.action.trim(), page: 1 });
        }}>
        <Input label="Actor" placeholder="operator:kwanda" value={draft.actor}
          onChange={(event) => setDraft((d) => ({ ...d, actor: event.target.value }))} />
        <Input label="Action" placeholder="exact action name" value={draft.action}
          onChange={(event) => setDraft((d) => ({ ...d, action: event.target.value }))} />
        <Select label="Decision" value={draft.decision}
          onChange={(event) => setDraft((d) => ({ ...d, decision: event.target.value }))}
          options={[
            { value: "", label: "All" },
            { value: "allow", label: "Allow" },
            { value: "deny", label: "Deny" },
          ]} />
        <Input label="From" type="date" value={draft.from}
          onChange={(event) => setDraft((d) => ({ ...d, from: event.target.value }))} />
        <Input label="To" type="date" value={draft.to}
          onChange={(event) => setDraft((d) => ({ ...d, to: event.target.value }))} />
        <div className="flex items-end gap-2">
          <Button type="submit" variant="secondary" loading={pending}>Apply</Button>
          {filtered ? (
            <Button variant="ghost" onClick={() => {
              const empty = { actor: "", action: "", decision: "", from: "", to: "" };
              setDraft(empty);
              go({ ...empty, page: 1 });
            }}>Clear</Button>
          ) : null}
        </div>
      </form>

      <div className="panel overflow-hidden">
        {page.items.length === 0 ? (
          <EmptyState title={filtered ? "No audit entries match these filters" : "No audit entries yet"}
            description="Audit entries are append-only and appear when the API records an action or decision." />
        ) : (
          <ul className="divide-y divide-line">
            {page.items.map((event) => (
              <li key={event.id} className="px-5 py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Badge tone={event.decision === "allow" ? "ok" : "danger"}>{event.decision}</Badge>
                  <span className="text-[13px] text-ink">{event.action.replaceAll("_", " ")}</span>
                  <span className="text-[12px] text-muted">{event.actor}</span>
                  {event.assessment_id ? (
                    <span className="font-mono text-[10px] text-faint">{event.assessment_id.slice(0, 8)}</span>
                  ) : null}
                  <span className="ml-auto text-[11px] text-faint">{formatDate(event.created_at)}</span>
                </div>
                <details className="mt-1.5 group">
                  <summary className="cursor-pointer text-[11px] text-faint hover:text-ink">
                    Raw record
                  </summary>
                  <pre className="mt-2 max-h-64 overflow-auto rounded-md border border-line bg-canvas-2 p-3 text-[11px] leading-5 text-muted">
{JSON.stringify(event, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-muted">
        <span>
          {page.total === 0
            ? "0 entries"
            : `${(page.page - 1) * page.page_size + 1}–${Math.min(page.page * page.page_size, page.total)} of ${page.total}`}
        </span>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" disabled={page.page <= 1 || pending}
            onClick={() => go({ page: page.page - 1 })}>Previous</Button>
          <span>Page {page.page} of {totalPages}</span>
          <Button size="sm" variant="secondary" disabled={page.page >= totalPages || pending}
            onClick={() => go({ page: page.page + 1 })}>Next</Button>
        </div>
      </div>
    </div>
  );
}
