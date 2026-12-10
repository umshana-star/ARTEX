import { Skeleton } from "@/components/ui/skeleton";

export default function AssetsLoading() {
  return (
    <div className="space-y-5" aria-busy="true">
      <div className="h-8 w-64 animate-pulse rounded bg-surface-3" />
      <div className="panel p-4"><Skeleton lines={2} /></div>
      <div className="panel p-5"><Skeleton lines={8} /></div>
    </div>
  );
}
