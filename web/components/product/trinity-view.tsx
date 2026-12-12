"use client";

import { CircleSlash, Play, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { clientSend } from "@/lib/phase4";
import {
  fetchJson,
  formatDuration,
  stateTone,
  type JobState,
  type TrinityPlan,
  type TrinityRun,
} from "@/lib/phase5";

type TargetOption = { assessment_id: string; value: string; name: string };

export function TrinityView({
  targets,
  initialPlans,
  isOperator,
}: {
  targets: TargetOption[];
  initialPlans: TrinityPlan[];
  isOperator: boolean;
}) {
  const { push } = useToast();
  const first = targets[0];
  const [assessmentId, setAssessmentId] = useState(first?.assessment_id ?? "");
  const [target, setTarget] = useState(first?.value ?? "");
  const [objective, setObjective] = useState("");
  const [plan, setPlan] = useState<TrinityPlan | null>(null);
  const [dropped, setDropped] = useState<Record<string, boolean>>({});
  const [plans, setPlans] = useState<TrinityPlan[]>(initialPlans);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [run, setRun] = useState<TrinityRun | null>(null);

  const live = run !== null && (run.state === "queued" || run.state === "running");

  const loadRun = useCallback(async (id: string) => {
    try {
      setRun(await fetchJson<TrinityRun>(`/api/trinity/runs/${id}`));
    } catch {
      // The poll failure is shown by the next successful read; keep the last view.
    }
  }, []);

  useEffect(() => {
    if (!live || !run) return;
    const timer = window.setInterval(() => void loadRun(run.id), 2000);
    return () => window.clearInterval(timer);
  }, [live, run, loadRun]);

  function chooseTarget(assessment: string) {
    const chosen = targets.find((t) => t.assessment_id === assessment);
    setAssessmentId(assessment);
    setTarget(chosen?.value ?? "");
    setPlan(null);
    setRun(null);
  }

  async function makePlan(event: React.FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    setPlan(null);
    setRun(null);
    try {
      const created = await clientSend<TrinityPlan>("/api/trinity/plan", "POST", {
        assessment_id: assessmentId,
        objective,
        target,
      });
      setPlan(created);
      setDropped({});
      setPlans((current) => [created, ...current].slice(0, 20));
      if (created.status === "refused") {
        push("The planner refused this objective. Nothing will run.", "error");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "The plan could not be created.");
    } finally {
      setPending(false);
    }
  }

  async function approveAndRun() {
    if (!plan) return;
    const intentIds = plan.intents.filter((i) => !dropped[i.id]).map((i) => i.id);
    if (intentIds.length === 0) {
      setError("Keep at least one intent before you run the plan.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const started = await clientSend<{ plan: TrinityPlan; job: { id: string } }>(
        "/api/trinity/runs",
        "POST",
        { plan_id: plan.id, intent_ids: intentIds },
      );
      setPlan(started.plan);
      push("Plan approved. The run has started.", "success");
      await loadRun(started.job.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The run could not start.");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.1fr_1fr]">
      <div className="space-y-4">
        <Card>
          <CardHeader title="Objective" description="What should Trinity plan, on which authorized target?" />
          <CardBody className="space-y-3">
            {targets.length === 0 ? (
              <EmptyState title="There is no authorized target"
                description="Authorize an assessment first. Trinity plans only inside the authorized scope." />
            ) : (
              <form onSubmit={makePlan} className="space-y-3">
                <Select label="Authorized target" value={assessmentId}
                  onChange={(event) => chooseTarget(event.target.value)}
                  options={targets.map((t) => ({
                    value: t.assessment_id,
                    label: `${t.value} · ${t.name}`,
                  }))} />
                <div className="rounded-md border border-line bg-canvas-2/60 px-3 py-2">
                  <p className="flex items-center gap-1.5 text-[11px] text-faint">
                    <ShieldCheck className="size-3.5" aria-hidden="true" /> Scope check before anything runs
                  </p>
                  <p className="mt-1 font-mono text-[12px] text-ink">{target || "no target selected"}</p>
                  <p className="mt-1 text-[11px] text-muted">
                    The planner refuses any objective that names a host outside this scope. The same
                    check runs again for each intent at execution time.
                  </p>
                </div>
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="objective" className="text-[13px] font-medium text-ink">Objective</label>
                  <textarea id="objective" required minLength={3} rows={3}
                    value={objective}
                    onChange={(event) => setObjective(event.target.value)}
                    placeholder="Review the public surface and confirm recorded findings."
                    className="w-full rounded-md border border-line-strong bg-canvas-2 px-3 py-2 text-sm text-ink placeholder:text-faint" />
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button type="submit" variant="primary" loading={pending} disabled={!isOperator}
                    title={!isOperator ? "Only an operator can plan a Trinity run" : undefined}
                    icon={<Sparkles className="size-4" aria-hidden="true" />}>
                    Check scope and plan
                  </Button>
                  {!isOperator ? (
                    <span className="text-[11px] text-muted">Only an operator can plan or run.</span>
                  ) : null}
                </div>
              </form>
            )}
            {error ? (
              <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
                {error}
              </p>
            ) : null}
          </CardBody>
        </Card>

        {plan ? (
          plan.status === "refused" ? (
            <div role="alert" className="rounded-md border border-[rgba(248,113,113,0.4)] bg-[rgba(248,113,113,0.1)] p-4">
              <p className="flex items-center gap-2 text-[13px] font-medium text-[#fecaca]">
                <CircleSlash className="size-4" aria-hidden="true" /> Refused
              </p>
              <p className="mt-1 text-[13px] text-[#fecaca]">{plan.refusal}</p>
            </div>
          ) : (
            <Card>
              <CardHeader title="Plan" description="Each intent shows its tool, why it runs and its scope check."
                action={<Badge tone="blue">{plan.status}</Badge>} />
              <CardBody className="space-y-3">
                {plan.rationale ? (
                  <details className="rounded-md border border-line bg-canvas-2/60 px-3 py-2">
                    <summary className="cursor-pointer text-[11px] text-faint hover:text-ink">
                      Planner rationale (model output, not a decision)
                    </summary>
                    <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-[11px] leading-5 text-muted">
{plan.rationale}
                    </pre>
                  </details>
                ) : null}
                {plan.intents.length === 0 ? (
                  <EmptyState title="The plan has no new intents"
                    description="Every intent was already recorded, so the planner did not repeat it." />
                ) : (
                  <ul className="space-y-2">
                    {plan.intents.map((intent) => {
                      const isDropped = dropped[intent.id] ?? false;
                      return (
                        <li key={intent.id}
                          className={`rounded-md border border-line bg-canvas-2/60 p-3 ${isDropped ? "opacity-50" : ""}`}>
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone="blue">{intent.tool}</Badge>
                            <span className="font-mono text-[11px] text-ink">{intent.target}</span>
                            {intent.requires_approval ? <Badge tone="warn">needs approval</Badge> : null}
                            <Button size="sm" variant="ghost" className="ml-auto"
                              aria-label={isDropped ? "Keep this intent" : "Drop this intent"}
                              title={isDropped ? "Keep this intent" : "Drop this intent"}
                              onClick={() => setDropped((d) => ({ ...d, [intent.id]: !isDropped }))}>
                              <Trash2 className="size-3.5" aria-hidden="true" />
                              {isDropped ? "Keep" : "Drop"}
                            </Button>
                          </div>
                          <p className="mt-1 text-[12px] text-muted">{intent.why}</p>
                          <p className="mt-1 text-[11px] text-faint">{intent.scope_check}</p>
                        </li>
                      );
                    })}
                  </ul>
                )}
                {plan.intents.length === 0 ? (
                  <p className="text-[12px] text-muted">
                    Change the objective so the planner has work that is not already recorded.
                  </p>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="primary" loading={pending}
                      disabled={!isOperator || plan.status === "approved"}
                      icon={<Play className="size-4" aria-hidden="true" />}
                      onClick={approveAndRun}>
                      Approve and run
                    </Button>
                    <span className="text-[11px] text-muted">
                      Approval is recorded with your identity. The gate still decides what runs.
                    </span>
                  </div>
                )}
              </CardBody>
            </Card>
          )
        ) : null}

        <Card>
          <CardHeader title="Recent plans" description="Proposed and refused plans are kept." />
          <CardBody className="space-y-2">
            {plans.length === 0 ? (
              <p className="text-[13px] text-muted">No plan has been made yet.</p>
            ) : (
              <ul className="divide-y divide-line text-[12px]">
                {plans.slice(0, 6).map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center gap-2 py-2">
                    <Badge tone={item.status === "refused" ? "danger" : item.status === "approved" ? "ok" : "warn"}>
                      {item.status}
                    </Badge>
                    <span className="min-w-0 flex-1 truncate text-ink">{item.objective}</span>
                    <span className="text-faint">
                      {item.intents.length} intent{item.intents.length === 1 ? "" : "s"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>

      <div className="space-y-4">
        <Card>
          <CardHeader title="Run" description="Planner, worker and verifier steps, live."
            action={run ? <Badge tone={stateTone(run.state as JobState)}>{run.state}</Badge> : null} />
          <CardBody className="space-y-3">
            {!run ? (
              <EmptyState title="No run yet"
                description="Approve a plan to start a run. The run view appears here and updates while it works." />
            ) : (
              <>
                <div className="flex items-center gap-3">
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3">
                    <div className="h-full rounded-full bg-accent transition-[width] duration-500"
                      style={{ width: `${run.progress}%` }} />
                  </div>
                  <span className="font-mono text-[12px] text-ink">{run.progress}%</span>
                </div>
                <p className="text-[12px] text-muted">{run.progress_detail ?? "No progress note."}</p>
                {run.error ? (
                  <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[12px] text-[#fecaca]">
                    {run.error}
                  </p>
                ) : null}
                {(["planner", "worker", "verifier"] as const).map((role) => (
                  <div key={role} className="space-y-1.5">
                    <p className="text-[11px] uppercase tracking-[0.08em] text-faint">{role}</p>
                    {(run.traces[role] ?? []).length === 0 ? (
                      <p className="text-[12px] text-muted">No {role} step yet.</p>
                    ) : (
                      <ul className="space-y-1.5">
                        {(run.traces[role] ?? []).map((step) => (
                          <li key={step.id} className="rounded-md border border-line bg-canvas-2/60 px-3 py-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-[12px] text-ink">{step.name}</span>
                              <Badge tone={step.state === "ok" ? "ok" : step.state === "failed" ? "danger" : "warn"}>
                                {step.state}
                              </Badge>
                              <span className="ml-auto text-[11px] text-faint">{formatDuration(step.duration_ms)}</span>
                            </div>
                            {step.detail && Object.keys(step.detail).length > 0 ? (
                              <details className="mt-1">
                                <summary className="cursor-pointer text-[11px] text-faint hover:text-ink">Trace</summary>
                                <pre className="mt-1 max-h-48 overflow-auto rounded border border-line bg-canvas-2 p-2 text-[11px] leading-5 text-muted">
{JSON.stringify(step.detail, null, 2)}
                                </pre>
                              </details>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
                <div className="grid grid-cols-2 gap-2 border-t border-line pt-3 text-[11px] text-muted">
                  <span>{run.usage.steps} steps</span>
                  <span className="text-right font-mono text-ink">
                    {run.usage.prompt_tokens + run.usage.completion_tokens} tokens · ${run.usage.cost_usd.toFixed(4)}
                  </span>
                </div>
                {run.state === "completed" ? (
                  <p className="text-[12px] text-muted">
                    {run.result?.verification
                      ? `Verification: ${(run.result.verification as Record<string, unknown>).confirmed_with_evidence ?? 0} confirmed with evidence, ${(run.result.verification as Record<string, unknown>).rejected_without_evidence ?? 0} rejected without evidence.`
                      : "The run finished."}
                  </p>
                ) : null}
                <a href={`/operations/${run.id}`} className="inline-block text-[12px] text-accent hover:underline">
                  Open the full run trace →
                </a>
              </>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Resulting findings" description="Verification needs evidence. Links open the finding." />
          <CardBody>
            {run && run.state === "completed" ? (
              <a href="/findings" className="text-[13px] text-accent hover:underline">
                Review findings and their verification
              </a>
            ) : (
              <p className="text-[12px] text-muted">
                Findings appear after the verifier has reviewed the stored evidence.
              </p>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
