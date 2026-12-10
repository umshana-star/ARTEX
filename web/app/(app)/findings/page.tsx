import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Findings" };

export default function FindingsPage() {
  return <SectionPage href="/findings" />;
}
