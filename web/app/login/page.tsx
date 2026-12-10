"use client";

import { ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") ?? "/";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      const res = await fetch("/api/artex/operator/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ username, password }),
      });

      if (res.ok) {
        router.replace(next.startsWith("/") ? next : "/");
        router.refresh();
        return;
      }

      if (res.status === 401) {
        setError("Wrong username or password.");
      } else if (res.status === 429) {
        setError("Too many failed attempts. Wait a few minutes and try again.");
      } else if (res.status === 502) {
        setError("The ARTEX API is not reachable. Start the backend and try again.");
      } else {
        setError(`Sign-in failed (HTTP ${res.status}).`);
      }
    } catch {
      setError("Could not reach the web server. Check your connection and try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="flex min-h-dvh items-center justify-center px-4 py-10">
      <div className="w-full max-w-[380px]">
        <div className="mb-6 flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-lg border border-line bg-surface-2 text-accent">
            <ShieldCheck aria-hidden="true" className="size-5" />
          </span>
          <div className="leading-tight">
            <div className="text-sm font-semibold tracking-tight text-ink">ARTEX Trinity</div>
            <div className="text-[11px] uppercase tracking-[0.14em] text-faint">
              Authorized assessments
            </div>
          </div>
        </div>

        <div className="panel p-6">
          <h1 className="text-lg font-semibold tracking-tight text-ink">Sign in</h1>
          <p className="mt-1 text-[13px] text-muted">
            Use the operator account configured on the ARTEX API.
          </p>

          <form onSubmit={onSubmit} className="mt-5 space-y-3.5">
            <Input
              label="Username"
              name="username"
              autoComplete="username"
              autoFocus
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
            <Input
              label="Password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />

            {error ? (
              <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
                {error}
              </p>
            ) : null}

            <Button type="submit" variant="primary" loading={pending} className="w-full">
              {pending ? "Signing in…" : "Sign in"}
            </Button>
          </form>
        </div>

        <p className="mt-4 text-center text-[11px] text-faint">
          Access is limited to authorized targets and approved scope.
        </p>
      </div>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<main className="min-h-dvh" />}>
      <LoginForm />
    </Suspense>
  );
}
