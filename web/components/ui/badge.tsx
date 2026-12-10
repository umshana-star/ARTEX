import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

export type Tone =
  | "neutral"
  | "blue"
  | "violet"
  | "ok"
  | "warn"
  | "danger"
  | "offline"
  | "critical"
  | "high"
  | "medium"
  | "low"
  | "info";

const TONE: Record<Tone, string> = {
  neutral: "border-line-strong bg-surface-2 text-muted",
  blue: "border-[rgba(59,130,246,0.35)] bg-accent-soft text-[#93bbfd]",
  violet: "border-[rgba(139,92,246,0.35)] bg-violet-soft text-[#c4b5fd]",
  ok: "border-[rgba(52,211,153,0.35)] bg-[rgba(52,211,153,0.12)] text-[#6ee7b7]",
  warn: "border-[rgba(251,191,36,0.35)] bg-[rgba(251,191,36,0.12)] text-[#fcd34d]",
  danger: "border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.12)] text-[#fca5a5]",
  offline: "border-line bg-surface-2 text-faint",
  critical: "border-[rgba(239,68,68,0.4)] bg-[rgba(239,68,68,0.14)] text-[#fca5a5]",
  high: "border-[rgba(249,115,22,0.4)] bg-[rgba(249,115,22,0.12)] text-[#fdba74]",
  medium: "border-[rgba(234,179,8,0.4)] bg-[rgba(234,179,8,0.12)] text-[#fde047]",
  low: "border-[rgba(34,197,94,0.4)] bg-[rgba(34,197,94,0.12)] text-[#86efac]",
  info: "border-[rgba(100,116,139,0.5)] bg-[rgba(100,116,139,0.14)] text-[#cbd5e1]",
};

export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-5",
        TONE[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

const SEVERITY_TONE: Record<string, Tone> = {
  critical: "critical",
  high: "high",
  medium: "medium",
  low: "low",
  info: "info",
};

export function SeverityBadge({ severity }: { severity: string }) {
  const key = severity.toLowerCase();
  return (
    <Badge tone={SEVERITY_TONE[key] ?? "neutral"}>
      <span
        aria-hidden="true"
        className="size-1.5 rounded-full"
        style={{ background: `var(--sev-${key}, var(--offline))` }}
      />
      {severity}
    </Badge>
  );
}

const STATUS_TONE: Record<string, Tone> = {
  online: "ok",
  ok: "ok",
  completed: "ok",
  verified: "ok",
  running: "blue",
  authorized: "blue",
  pending: "warn",
  limited: "warn",
  draft: "neutral",
  unverified: "neutral",
  offline: "offline",
  failed: "danger",
  denied: "danger",
  archived: "offline",
};

export function StatusBadge({ status }: { status: string }) {
  const key = status.toLowerCase();
  return <Badge tone={STATUS_TONE[key] ?? "neutral"}>{status}</Badge>;
}
