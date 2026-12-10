import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Overview" };

export default function OverviewPage() {
  return <SectionPage href="/" />;
}
