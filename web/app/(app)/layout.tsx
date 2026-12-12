import { redirect } from "next/navigation";

import { AppShell } from "@/components/shell/app-shell";
import { ErrorState } from "@/components/ui/empty-state";
import { ToastProvider } from "@/components/ui/toast";
import { ApiError, getHealth, getMe } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  let me;
  try {
    me = await getMe();
  } catch (error) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      redirect("/login");
    }
    return (
      <main className="flex min-h-dvh items-center justify-center px-4">
        <div className="panel w-full max-w-lg">
          <ErrorState
            title="ARTEX API is not reachable"
            description="The web app could not reach the FastAPI service. Start the backend or check ARTEX_API_URL, then reload this page."
          />
        </div>
      </main>
    );
  }

  const health = await getHealth();

  return (
    <ToastProvider>
      <AppShell me={me} apiOnline={health?.status === "ok"}>
        {children}
      </AppShell>
    </ToastProvider>
  );
}
