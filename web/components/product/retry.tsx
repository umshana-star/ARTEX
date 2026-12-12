"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { Button } from "@/components/ui/button";

/** Error panel with a retry that refetches the server component. */
export function RetryPanel({
  title = "Could not load this data",
  description,
}: {
  title?: string;
  description?: string;
}) {
  const router = useRouter();
  const [pending, start] = useTransition();

  return (
    <div role="alert" className="panel p-8 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-[13px] text-muted">
        {description ?? "The ARTEX API did not answer. Check that the backend is running, then retry."}
      </p>
      <div className="mt-4 flex justify-center">
        <Button
          onClick={() => start(() => router.refresh())}
          loading={pending}
          variant="secondary"
        >
          Retry
        </Button>
      </div>
    </div>
  );
}
