import { Skeleton } from "@/components/ui/skeleton";

export default function OverviewLoading() {
  return (
    <div className="space-y-5" aria-busy="true">
      <div className="h-8 w-48 animate-pulse rounded bg-surface-3" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="panel px-5 py-4">
            <Skeleton lines={2} />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="panel p-5 lg:col-span-2"><Skeleton lines={6} /></div>
        <div className="panel p-5"><Skeleton lines={5} /></div>
      </div>
      <div className="panel p-5"><Skeleton lines={4} /></div>
    </div>
  );
}
