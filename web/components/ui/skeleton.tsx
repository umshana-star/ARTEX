import { cn } from "@/lib/cn";

export function Skeleton({
  className,
  lines = 1,
}: {
  className?: string;
  lines?: number;
}) {
  return (
    <div role="status" aria-label="Loading" className="space-y-2">
      {Array.from({ length: lines }).map((_, index) => (
        <div
          key={index}
          className={cn(
            "h-3 animate-pulse rounded bg-surface-3",
            index === 0 ? "w-3/4" : index === lines - 1 ? "w-1/2" : "w-full",
            className,
          )}
        />
      ))}
      <span className="sr-only">Loading…</span>
    </div>
  );
}
