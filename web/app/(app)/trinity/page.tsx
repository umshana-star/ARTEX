import type { Metadata } from "next";

import { RetryPanel } from "@/components/product/retry";
import { TrinityView } from "@/components/product/trinity-view";
import { getMe, serverApi } from "@/lib/api";
import type { TrinityPlan } from "@/lib/phase5";
import type { TargetList } from "@/lib/product";

export const metadata: Metadata = { title: "Trinity AI" };
export const dynamic = "force-dynamic";

export default async function TrinityPage() {
  try {
    const [targets, plans, me] = await Promise.all([
      serverApi<TargetList>("/api/targets?page_size=100"),
      serverApi<{ items: TrinityPlan[]; total: number }>("/api/trinity/plan"),
      getMe(),
    ]);
    const authorized = targets.items
      .filter((t) => t.scope_status === "authorized")
      .map((t) => ({ assessment_id: t.assessment_id, value: t.value, name: t.assessment_name }));
    return (
      <section aria-labelledby="trinity-title" className="space-y-4">
        <header>
          <h1 id="trinity-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Trinity AI
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            A planner proposes intents, you approve them, workers run only in-scope intents, and the
            verifier needs stored evidence before it confirms a finding. The gate still decides.
          </p>
        </header>
        <TrinityView targets={authorized} initialPlans={plans.items} isOperator={me.is_operator} />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Trinity AI</h1>
        <RetryPanel title="Trinity could not load"
          description="The ARTEX API did not answer. Start the backend, then retry." />
      </section>
    );
  }
}
