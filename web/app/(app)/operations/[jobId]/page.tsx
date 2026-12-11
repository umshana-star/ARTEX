import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { JobDetailView } from "@/components/product/job-detail-view";
import { RetryPanel } from "@/components/product/retry";
import { ApiError, serverApi } from "@/lib/api";
import type { JobDetail } from "@/lib/phase5";

export const metadata: Metadata = { title: "Run detail" };
export const dynamic = "force-dynamic";

export default async function JobDetailPage({ params }: { params: Promise<{ jobId: string }> }) {
  const { jobId } = await params;
  try {
    const job = await serverApi<JobDetail>(`/api/jobs/${jobId}`);
    return (
      <section className="space-y-4">
        <Link href="/operations" className="text-[12px] text-muted hover:text-ink">
          ← Operations
        </Link>
        <JobDetailView initial={job} />
      </section>
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    return (
      <section className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink">Run</h1>
        <RetryPanel title="This run could not load"
          description="The ARTEX API did not answer, or this run id does not exist." />
      </section>
    );
  }
}
