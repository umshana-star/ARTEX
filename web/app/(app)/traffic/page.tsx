import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Traffic Inspector" };

export default function TrafficPage() {
  return <SectionPage href="/traffic" />;
}
