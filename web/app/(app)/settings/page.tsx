import type { Metadata } from "next";

import { RetryPanel } from "@/components/product/retry";
import { SettingsForm } from "@/components/product/settings-form";
import { getMe, serverApi } from "@/lib/api";
import type { Settings, Usage } from "@/lib/phase4";

export const metadata: Metadata = { title: "Settings" };
export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  try {
    const [settings, usage, me] = await Promise.all([
      serverApi<Settings>("/api/settings"),
      serverApi<Usage>("/api/usage"),
      getMe(),
    ]);
    return (
      <section aria-labelledby="settings-title" className="space-y-4">
        <header>
          <h1 id="settings-title" className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Settings
          </h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted">
            Safe settings only. Saved values are validated field by field, and secrets never leave the server.
          </p>
        </header>
        <SettingsForm initial={settings} usage={usage} isOperator={me.is_operator} />
      </section>
    );
  } catch {
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">Settings</h1>
        <RetryPanel title="Settings could not load"
          description="The ARTEX API did not answer. Start the backend, then retry." />
      </section>
    );
  }
}
