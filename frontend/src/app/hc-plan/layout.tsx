import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { HcShell } from "@/components/shell/HcShell";

export const metadata: Metadata = {
  title: "HC Plan · SPP Iberia",
  description: "Headcount plan of SPP Iberia: levels, joiners, exits and promotions of the plan year against the year before.",
};

export default function HcPlanLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={null}>
      <HcShell>{children}</HcShell>
    </Suspense>
  );
}
