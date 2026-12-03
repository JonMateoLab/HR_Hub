import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { AppShell } from "@/components/shell/AppShell";

export const metadata: Metadata = {
  title: "Chargeability Monitor · Iberia",
  description: "Iberia chargeability: reconciled figures, exception alerts with their cause, and data quality.",
};

export default function ChargeabilityLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={null}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
