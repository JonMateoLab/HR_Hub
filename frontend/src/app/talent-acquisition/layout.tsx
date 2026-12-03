import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { TaShell } from "@/components/shell/TaShell";

export const metadata: Metadata = {
  title: "Talent Acquisition · SPP Iberia",
  description: "Managed demand and candidate pipeline of SPP Iberia: open, frozen, canceled and filled positions, ageing, offers and joiners.",
};

export default function TalentAcquisitionLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={null}>
      <TaShell>{children}</TaShell>
    </Suspense>
  );
}
