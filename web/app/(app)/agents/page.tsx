import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Agents" };

export default function AgentsPage() {
  return <SectionPage href="/agents" />;
}
