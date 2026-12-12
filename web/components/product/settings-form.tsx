"use client";

import { Plus, Save, Trash2, Undo2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import {
  ApiFieldsError,
  clientSend,
  type AIProfile,
  type Settings,
  type Usage,
} from "@/lib/phase4";

const KNOWN_SECRETS = [
  { name: "anthropic_api_key", label: "Anthropic API key" },
  { name: "modal_research_key", label: "Modal research key" },
  { name: "modal_coder_key", label: "Modal coder key" },
  { name: "modal_reviewer_key", label: "Modal reviewer key" },
];

function editable(s: Settings) {
  return {
    ai_providers: s.ai_providers,
    workers: s.workers,
    budgets: s.budgets,
    approval_policy: s.approval_policy,
    scope_rules: s.scope_rules,
    noise_profile: s.noise_profile,
  };
}

export function SettingsForm({
  initial,
  usage,
  isOperator,
}: {
  initial: Settings;
  usage: Usage;
  isOperator: boolean;
}) {
  const router = useRouter();
  const { push } = useToast();
  const [draft, setDraft] = useState<Settings>(initial);
  const [ports, setPorts] = useState(initial.scope_rules.allowed_ports.join(", "));
  const [replacement, setReplacement] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const baseline = useMemo(() => JSON.stringify(editable(initial)), [initial]);
  const dirtyGroups = useMemo(() => {
    const now = editable(draft);
    const before = editable(initial) as Record<string, unknown>;
    return Object.keys(now).filter(
      (key) => JSON.stringify((now as Record<string, unknown>)[key]) !== JSON.stringify(before[key]),
    );
  }, [draft, initial]);
  const secretDirty = Object.values(replacement).some((v) => v.trim().length > 0);
  const dirty = dirtyGroups.length > 0 || secretDirty;

  function patch<K extends keyof Settings>(key: K, value: Settings[K]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  function setProfile(index: number, value: Partial<AIProfile>) {
    patch("ai_providers", draft.ai_providers.map((p, i) => (i === index ? { ...p, ...value } : p)));
  }

  function revert() {
    setDraft(initial);
    setPorts(initial.scope_rules.allowed_ports.join(", "));
    setReplacement({});
    setFields({});
    setError(null);
  }

  async function save() {
    if (!isOperator) return;
    setPending(true);
    setError(null);
    setFields({});
    try {
      const payload: Record<string, unknown> = {
        ...editable(draft),
        scope_rules: {
          ...draft.scope_rules,
          allowed_ports: ports
            .split(",")
            .map((p) => Number(p.trim()))
            .filter((p) => Number.isFinite(p) && p > 0),
        },
      };
      const secrets = Object.fromEntries(
        Object.entries(replacement).filter(([, value]) => value.trim().length > 0),
      );
      if (Object.keys(secrets).length > 0) payload.secrets = secrets;
      await clientSend<Settings>("/api/settings", "PUT", payload);
      setReplacement({});
      push("Settings saved. Secrets are stored encrypted and shown only as a hint.", "success");
      router.refresh();
    } catch (err) {
      if (err instanceof ApiFieldsError) {
        setFields(err.fields);
        setError(err.message);
      } else {
        setError("Could not save the settings. Check the API and try again.");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-4 pb-24">
      {!isOperator ? (
        <div className="rounded-md border border-[rgba(251,191,36,0.35)] bg-[rgba(251,191,36,0.1)] px-3 py-2 text-[13px] text-[#fcd34d]">
          Read-only: only an operator can change settings. You can see the current values.
        </div>
      ) : null}
      {error ? (
        <div role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
          {error}
        </div>
      ) : null}

      <Card>
        <CardHeader title="AI providers" description="Profiles the router may use. Secrets are set separately."
          action={<Button size="sm" variant="secondary" disabled={!isOperator}
            icon={<Plus className="size-3.5" aria-hidden="true" />}
            onClick={() => patch("ai_providers", [...draft.ai_providers, {
              name: "", provider: "modal", base_url: "", model: "", enabled: true,
            }])}>Add profile</Button>} />
        <CardBody className="space-y-3">
          {draft.ai_providers.length === 0 ? (
            <EmptyState title="No AI provider profiles"
              description="The router runs offline until a profile is added. Offline calls are free and recorded." />
          ) : (
            draft.ai_providers.map((profile, index) => (
              <div key={index} className="rounded-md border border-line bg-canvas-2/60 p-3">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-[1fr_150px_1.4fr_1fr_auto]">
                  <Input label="Name" value={profile.name} disabled={!isOperator}
                    error={fields[`ai_providers.${index}.name`]}
                    onChange={(e) => setProfile(index, { name: e.target.value })} />
                  <Select label="Provider" value={profile.provider} disabled={!isOperator}
                    error={fields[`ai_providers.${index}.provider`]}
                    onChange={(e) => setProfile(index, { provider: e.target.value as AIProfile["provider"] })}
                    options={[
                      { value: "offline", label: "Offline" },
                      { value: "claude", label: "Claude" },
                      { value: "modal", label: "Modal" },
                      { value: "openai_compatible", label: "OpenAI compatible" },
                    ]} />
                  <Input label="Base URL" value={profile.base_url ?? ""} disabled={!isOperator}
                    error={fields[`ai_providers.${index}.base_url`]}
                    placeholder="https://…"
                    onChange={(e) => setProfile(index, { base_url: e.target.value })} />
                  <Input label="Model" value={profile.model} disabled={!isOperator}
                    error={fields[`ai_providers.${index}.model`]}
                    onChange={(e) => setProfile(index, { model: e.target.value })} />
                  <div className="flex items-end gap-2">
                    <label className="flex h-9 items-center gap-2 text-[13px] text-muted">
                      <input type="checkbox" checked={profile.enabled} disabled={!isOperator}
                        onChange={(e) => setProfile(index, { enabled: e.target.checked })}
                        className="size-4 accent-[var(--accent)]" />
                      Enabled
                    </label>
                    <Button size="sm" variant="ghost" disabled={!isOperator} aria-label="Remove profile"
                      onClick={() => patch("ai_providers", draft.ai_providers.filter((_, i) => i !== index))}>
                      <Trash2 className="size-3.5" aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              </div>
            ))
          )}
          {fields.ai_providers ? <p role="alert" className="text-xs text-danger">{fields.ai_providers}</p> : null}
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Workers" description="How many tasks may run at the same time." />
          <CardBody className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Input label="Concurrency" type="number" min={1} max={16} disabled={!isOperator}
              value={draft.workers.concurrency} error={fields["workers.concurrency"]}
              onChange={(e) => patch("workers", { concurrency: Number(e.target.value) })} />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Budgets" description="Hard caps for spend and task size." />
          <CardBody className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Input label="Monthly cap (USD)" type="number" min={0} step="0.01" disabled={!isOperator}
              value={draft.budgets.monthly_usd} error={fields["budgets.monthly_usd"]}
              onChange={(e) => patch("budgets", { ...draft.budgets, monthly_usd: Number(e.target.value) })} />
            <Input label="Per assessment (USD)" type="number" min={0} step="0.01" disabled={!isOperator}
              value={draft.budgets.per_assessment_usd} error={fields["budgets.per_assessment_usd"]}
              onChange={(e) => patch("budgets", { ...draft.budgets, per_assessment_usd: Number(e.target.value) })} />
            <Input label="Max tokens per task" type="number" min={1} disabled={!isOperator}
              value={draft.budgets.max_tokens_per_task} error={fields["budgets.max_tokens_per_task"]}
              onChange={(e) => patch("budgets", { ...draft.budgets, max_tokens_per_task: Number(e.target.value) })} />
            <Input label="Max tasks per run" type="number" min={1} disabled={!isOperator}
              value={draft.budgets.max_tasks_per_run} error={fields["budgets.max_tasks_per_run"]}
              onChange={(e) => patch("budgets", { ...draft.budgets, max_tasks_per_run: Number(e.target.value) })} />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Approval policy" description="What needs an operator before it runs." />
          <CardBody className="space-y-3">
            <Check label="Operator required for writes" disabled={!isOperator}
              checked={draft.approval_policy.require_operator_for_writes}
              onChange={(v) => patch("approval_policy", { ...draft.approval_policy, require_operator_for_writes: v })} />
            <Check label="Confirmation required before a run" disabled={!isOperator}
              checked={draft.approval_policy.require_confirmation}
              onChange={(v) => patch("approval_policy", { ...draft.approval_policy, require_confirmation: v })} />
            <fieldset>
              <legend className="mb-1.5 text-[13px] font-medium text-ink">Allowed intensities</legend>
              <div className="flex flex-wrap gap-3">
                {["passive", "safe", "validated"].map((level) => (
                  <Check key={level} label={level} disabled={!isOperator}
                    checked={draft.approval_policy.allowed_intensities.includes(level)}
                    onChange={(on) => patch("approval_policy", {
                      ...draft.approval_policy,
                      allowed_intensities: on
                        ? [...draft.approval_policy.allowed_intensities, level]
                        : draft.approval_policy.allowed_intensities.filter((x) => x !== level),
                    })} />
                ))}
              </div>
              {fields["approval_policy.allowed_intensities"] ? (
                <p role="alert" className="mt-1 text-xs text-danger">{fields["approval_policy.allowed_intensities"]}</p>
              ) : null}
            </fieldset>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Scope rules" description="Default limits applied to every run." />
          <CardBody className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Select label="Default intensity" value={draft.scope_rules.default_intensity} disabled={!isOperator}
              error={fields["scope_rules.default_intensity"]}
              onChange={(e) => patch("scope_rules", { ...draft.scope_rules, default_intensity: e.target.value })}
              options={[
                { value: "passive", label: "Passive" },
                { value: "safe", label: "Safe" },
                { value: "validated", label: "Validated" },
              ]} />
            <Input label="Max targets" type="number" min={1} max={1000} disabled={!isOperator}
              value={draft.scope_rules.max_targets} error={fields["scope_rules.max_targets"]}
              onChange={(e) => patch("scope_rules", { ...draft.scope_rules, max_targets: Number(e.target.value) })} />
            <div className="sm:col-span-2">
              <Input label="Allowed ports" disabled={!isOperator} value={ports}
                hint="Comma-separated, 1–65535."
                error={fields["scope_rules.allowed_ports"]}
                onChange={(e) => setPorts(e.target.value)} />
            </div>
            <div className="sm:col-span-2">
              <Check label="Deny private and loopback ranges" disabled={!isOperator}
                checked={draft.scope_rules.deny_private_ranges}
                onChange={(v) => patch("scope_rules", { ...draft.scope_rules, deny_private_ranges: v })} />
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Noise profile" description="Request pacing for authorized testing." />
          <CardBody className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Select label="Level" value={draft.noise_profile.level} disabled={!isOperator}
              error={fields["noise_profile.level"]}
              onChange={(e) => patch("noise_profile", { ...draft.noise_profile, level: e.target.value })}
              options={[
                { value: "low", label: "Low" },
                { value: "medium", label: "Medium" },
                { value: "high", label: "High" },
              ]} />
            <Input label="Requests / second" type="number" min={0} step="0.1" disabled={!isOperator}
              value={draft.noise_profile.rate_limit_per_second}
              error={fields["noise_profile.rate_limit_per_second"]}
              onChange={(e) => patch("noise_profile", { ...draft.noise_profile, rate_limit_per_second: Number(e.target.value) })} />
            <Input label="Timeout (seconds)" type="number" min={1} max={120} disabled={!isOperator}
              value={draft.noise_profile.timeout_seconds} error={fields["noise_profile.timeout_seconds"]}
              onChange={(e) => patch("noise_profile", { ...draft.noise_profile, timeout_seconds: Number(e.target.value) })} />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Secrets" description="Write-only. The API returns only a masked hint." />
          <CardBody className="space-y-3">
            {KNOWN_SECRETS.map(({ name, label }) => {
              const current = draft.secrets.find((s) => s.name === name);
              return (
                <div key={name} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] text-ink">{label}</span>
                    {current ? (
                      <Badge tone="ok">set · {current.hint}</Badge>
                    ) : (
                      <Badge tone="neutral">not set</Badge>
                    )}
                  </div>
                  <Input label={`${label} replacement`} type="password" autoComplete="new-password"
                    disabled={!isOperator} value={replacement[name] ?? ""}
                    placeholder={current ? "Enter a new key to replace it" : "Enter the key to set it"}
                    error={fields[`secrets.${name}`]}
                    onChange={(e) => setReplacement((r) => ({ ...r, [name]: e.target.value }))} />
                </div>
              );
            })}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Usage" description="Real ModelCall rows for the current month." />
        <CardBody className="space-y-3">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Calls this month" value={usage.month_totals.calls} />
            <Stat label="Prompt tokens" value={usage.month_totals.prompt_tokens} />
            <Stat label="Completion tokens" value={usage.month_totals.completion_tokens} />
            <Stat label="Cost this month" value={`$${usage.month_totals.cost_usd.toFixed(4)}`} />
          </div>
          <div className="space-y-1 border-t border-line pt-3 text-[12px] text-muted">
            <div className="flex justify-between">
              <span>Monthly cap</span>
              <span className="font-mono text-ink">${usage.budget.monthly_cap_usd.toFixed(2)}</span>
            </div>
            <div className="flex justify-between">
              <span>Spent this month</span>
              <span className="font-mono text-ink">${usage.budget.spent_month_usd.toFixed(4)}</span>
            </div>
            <div className="flex justify-between">
              <span>Remaining</span>
              <span className="font-mono text-ink">${usage.budget.remaining_usd.toFixed(4)}</span>
            </div>
          </div>
          {usage.by_role.length > 0 ? (
            <ul className="space-y-1 border-t border-line pt-3 text-[12px]">
              {usage.by_role.map((row) => (
                <li key={row.role} className="flex justify-between">
                  <span className="text-muted">{row.role}</span>
                  <span className="font-mono text-ink">{row.calls} calls · ${row.cost_usd.toFixed(4)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="border-t border-line pt-3 text-[12px] text-muted">
              No AI calls recorded this month. Numbers are measured from ModelCall rows, never estimated.
            </p>
          )}
        </CardBody>
      </Card>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-canvas-2/95 px-4 py-3 backdrop-blur lg:pl-[264px]">
        <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-2">
          <span className="text-[12px] text-muted" role="status">
            {!isOperator
              ? "Read-only for your role."
              : dirty
                ? `${dirtyGroups.length + (secretDirty ? 1 : 0)} unsaved change${dirtyGroups.length + (secretDirty ? 1 : 0) === 1 ? "" : "s"}`
                : "No unsaved changes"}
          </span>
          <div className="flex gap-2">
            <Button variant="ghost" disabled={!dirty || !isOperator || pending}
              icon={<Undo2 className="size-4" aria-hidden="true" />} onClick={revert}>
              Revert
            </Button>
            <Button variant="primary" disabled={!dirty || !isOperator} loading={pending}
              icon={<Save className="size-4" aria-hidden="true" />} onClick={save}>
              Save changes
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}

function Check({
  label, checked, onChange, disabled,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label className="flex items-center gap-2 text-[13px] text-ink">
      <input type="checkbox" checked={checked} disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="size-4 accent-[var(--accent)]" />
      {label}
    </label>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-md border border-line bg-canvas-2/60 px-3 py-2">
      <div className="text-[10px] uppercase tracking-[0.08em] text-faint">{label}</div>
      <div className="mt-1 font-mono text-lg text-ink">{value}</div>
    </div>
  );
}
