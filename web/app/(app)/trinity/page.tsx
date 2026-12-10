import type { Metadata } from "next";

import { SectionPage } from "@/components/section-page";

export const metadata: Metadata = { title: "Trinity AI" };

export default function TrinityPage() {
  return <SectionPage href="/trinity" />;
}
