import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Activity & Audit" };

export default function ActivityPage() {
  return <SectionPage href="/activity" />;
}
