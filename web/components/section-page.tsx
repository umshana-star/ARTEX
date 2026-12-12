import { Construction } from "lucide-react";

import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { navItemByHref } from "@/lib/nav";

export function SectionPage({ href }: { href: string }) {
  const item = navItemByHref(href);
  const Icon = item.icon;

  return (
    <section aria-labelledby="section-title" className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.12em] text-faint">
            <Icon aria-hidden="true" className="size-3.5" />
            <span>ARTEX Trinity</span>
          </div>
          <h2
            id="section-title"
            className="mt-1.5 text-xl font-semibold tracking-tight text-ink sm:text-2xl"
          >
            {item.title}
          </h2>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">{item.description}</p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-[11px] text-muted">
          <Construction aria-hidden="true" className="size-3.5 text-warn" />
          Not built yet
        </span>
      </div>

      <Card>
        <EmptyState
          title={`${item.title} is not built yet`}
          description="This section will show live data from the ARTEX API in a later phase. No placeholder counts or sample records are shown."
        />
      </Card>
    </section>
  );
}
