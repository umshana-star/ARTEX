import type { Metadata } from "next";

import { RetryPanel } from "@/components/product/retry";
import { TrafficView } from "@/components/product/traffic-view";
import { serverApi } from "@/lib/api";
import type { TrafficList } from "@/lib/phase6";
import type { TargetList } from "@/lib/product";

export const metadata: Metadata = { title: "Traffic Inspector" };
export const dynamic = "force-dynamic";

export default async function TrafficPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const first = (key: string) => {
    const value = params[key];
    return Array.isArray(value) ? value[0] ?? "" : value ?? "";
  };
  const query = new URLSearchParams({ page: "1", page_size: "25", sort: "-started" });
  for (const key of ["target", "run", "host", "method", "status_class", "q"]) {
    const value = first(key);
    if (value) query.set(key, value);
  }

  try {
    const [list, targets] = await Promise.all([
      serverApi<TrafficList>(`/api/traffic?${query.toString()}`),
      serverApi<TargetList>("/api/targets?page_size=100"),
    ]);
    const options = targets.items
      .filter((target) => target.scope_status === "authorized")
      .map((target) => ({ value: target.value, name: target.assessment_name }));
    return (
      <section aria-labelledby="traffic-title" className="space-y-4">
        <header>
          <h1 id="traffic-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Traffic Inspector
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            Every HTTP request a run sends to a target, with the reply. Headers and bodies are
            redacted before they are stored, and bodies are encrypted at rest.
          </p>
        </header>
        <TrafficView
          initial={list}
          targets={options}
          initialFilters={{
            target: first("target"), run: first("run"), host: first("host"),
            method: first("method"), status_class: first("status_class"),
            q: first("q"),
          }}
        />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Traffic Inspector</h1>
        <RetryPanel
          title="Traffic could not load"
          description="The ARTEX API did not answer. Start the backend, then retry."
        />
      </section>
    );
  }
}
