import {
  Activity,
  Bot,
  Crosshair,
  FileText,
  LayoutDashboard,
  Network,
  ScanSearch,
  Settings,
  ShieldAlert,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  title: string;
  description: string;
  icon: LucideIcon;
};

export const NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Overview",
    title: "Overview",
    description:
      "Operational picture of authorized targets, tasks, assets and verified findings.",
    icon: LayoutDashboard,
  },
  {
    href: "/assets",
    label: "Targets & Assets",
    title: "Targets & Assets",
    description:
      "Authorized scope, discovered assets and coverage across the assessment surface.",
    icon: Network,
  },
  {
    href: "/trinity",
    label: "Trinity AI",
    title: "Trinity AI",
    description:
      "Planner, workers and verification. Every action stays inside authorized scope.",
    icon: Bot,
  },
  {
    href: "/operations",
    label: "Operations",
    title: "Operations",
    description: "Discovery, black-box runs, source analysis and validation activity.",
    icon: Workflow,
  },
  {
    href: "/agents",
    label: "Agents",
    title: "Agents",
    description: "Worker roles, concurrency, budgets and execution traces.",
    icon: Crosshair,
  },
  {
    href: "/findings",
    label: "Findings",
    title: "Findings",
    description: "Evidence-backed findings, verification status and remediation.",
    icon: ShieldAlert,
  },
  {
    href: "/traffic",
    label: "Traffic Inspector",
    title: "Traffic Inspector",
    description: "Redacted HTTP exchanges captured during authorized testing.",
    icon: ScanSearch,
  },
  {
    href: "/reports",
    label: "Reports",
    title: "Reports",
    description: "Assessment reports with scope, evidence and remediation status.",
    icon: FileText,
  },
  {
    href: "/activity",
    label: "Activity & Audit",
    title: "Activity & Audit",
    description: "Append-only record of authorization decisions and operator actions.",
    icon: Activity,
  },
  {
    href: "/settings",
    label: "Settings",
    title: "Settings",
    description: "Providers, models, budgets, approvals, scope rules and integrations.",
    icon: Settings,
  },
];

export function navItemByHref(href: string): NavItem {
  return NAV_ITEMS.find((item) => item.href === href) ?? NAV_ITEMS[0];
}

export function navItemFor(pathname: string): NavItem {
  if (pathname === "/") return NAV_ITEMS[0];
  return (
    NAV_ITEMS.find(
      (item) => item.href !== "/" && pathname.startsWith(item.href),
    ) ?? NAV_ITEMS[0]
  );
}
