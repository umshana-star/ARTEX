import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Operations" };

export default function OperationsPage() {
  return <SectionPage href="/operations" />;
}
