import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Targets & Assets" };

export default function AssetsPage() {
  return <SectionPage href="/assets" />;
}
