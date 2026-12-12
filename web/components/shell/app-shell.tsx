"use client";

import {
  ChevronLeft,
  ChevronRight,
  LogOut,
  Menu,
  ShieldCheck,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/cn";
import type { Operator } from "@/lib/api";
import { NAV_ITEMS, navItemFor } from "@/lib/nav";

export function AppShell({
  me,
  apiOnline,
  children,
}: {
  me: Operator;
  apiOnline: boolean;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { push } = useToast();
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const current = navItemFor(pathname);

  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!drawerOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setDrawerOpen(false);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  async function signOut() {
    setSigningOut(true);
    try {
      const res = await fetch("/api/artex/operator/logout", { method: "POST" });
      if (!res.ok) throw new Error("logout failed");
      router.replace("/login");
      router.refresh();
    } catch {
      push("Could not sign out. Check that the API is running and try again.", "error");
      setSigningOut(false);
    }
  }

  const nav = (compact: boolean) => (
    <nav aria-label="Sections" className="flex flex-col gap-0.5 px-2">
      {NAV_ITEMS.map((item) => {
        const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            title={compact ? item.label : undefined}
            className={cn(
              "group flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] transition-colors",
              active
                ? "bg-accent-soft text-ink"
                : "text-muted hover:bg-surface-2 hover:text-ink",
              compact && "justify-center px-0",
            )}
          >
            <Icon
              aria-hidden="true"
              className={cn("size-4 shrink-0", active ? "text-accent" : "text-faint")}
            />
            <span className={cn("truncate", compact && "sr-only")}>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-dvh">
      {/* Desktop sidebar */}
      <aside
        className={cn(
          "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-canvas-2/80 backdrop-blur lg:flex",
          collapsed ? "w-[72px]" : "w-[248px]",
        )}
      >
        <div className={cn("flex h-14 items-center gap-2 border-b border-line px-4", collapsed && "justify-center px-0")}>
          <ShieldCheck aria-hidden="true" className="size-5 shrink-0 text-accent" />
          {!collapsed ? (
            <div className="min-w-0 leading-tight">
              <div className="truncate text-[13px] font-semibold tracking-tight text-ink">ARTEX Trinity</div>
              <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Assessment platform</div>
            </div>
          ) : null}
        </div>
        <div className="flex-1 overflow-y-auto py-3">{nav(collapsed)}</div>
        <div className="border-t border-line p-2">
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!collapsed}
            className={cn(
              "flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-[12px] text-muted transition-colors hover:bg-surface-2 hover:text-ink",
              collapsed && "justify-center px-0",
            )}
          >
            {collapsed ? (
              <ChevronRight className="size-4" aria-hidden="true" />
            ) : (
              <>
                <ChevronLeft className="size-4" aria-hidden="true" />
                <span>Collapse</span>
              </>
            )}
          </button>
        </div>
      </aside>

      {/* Mobile drawer */}
      {drawerOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close navigation"
            tabIndex={-1}
            onClick={() => setDrawerOpen(false)}
            className="absolute inset-0 bg-[rgba(3,5,8,0.7)]"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Navigation"
            className="absolute inset-y-0 left-0 flex w-[264px] flex-col border-r border-line bg-canvas-2 shadow-pop"
          >
            <div className="flex h-14 items-center justify-between border-b border-line px-4">
              <div className="flex items-center gap-2">
                <ShieldCheck aria-hidden="true" className="size-5 text-accent" />
                <span className="text-[13px] font-semibold text-ink">ARTEX Trinity</span>
              </div>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                aria-label="Close navigation"
                className="rounded-md p-1 text-muted hover:bg-surface-2 hover:text-ink"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto py-3">{nav(false)}</div>
          </div>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur sm:px-6">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open navigation"
            aria-expanded={drawerOpen}
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-ink lg:hidden"
          >
            <Menu className="size-5" aria-hidden="true" />
          </button>

          <div className="min-w-0 flex-1">
            <h1 className="truncate text-[15px] font-semibold tracking-tight text-ink">
              {current.title}
            </h1>
          </div>

          <div className="hidden items-center gap-2 sm:flex">
            <Badge tone={apiOnline ? "ok" : "danger"}>
              <span
                aria-hidden="true"
                className="size-1.5 rounded-full"
                style={{ background: apiOnline ? "var(--ok)" : "var(--danger)" }}
              />
              {apiOnline ? "API online" : "API offline"}
            </Badge>
            <Badge tone="violet">Dev · Local scope</Badge>
          </div>

          <div className="flex items-center gap-3 border-l border-line pl-3">
            <div className="hidden text-right leading-tight sm:block">
              <div className="text-[12px] font-medium text-ink">{me.username}</div>
              <div className="text-[10px] uppercase tracking-[0.1em] text-faint">
                {me.is_operator ? "Operator" : "Reviewer"}
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={signOut}
              loading={signingOut}
              icon={<LogOut className="size-3.5" aria-hidden="true" />}
            >
              Sign out
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 sm:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}
