import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { AtShell } from "@/components/shell/AtShell";

export const metadata: Metadata = {
  title: "Attrition · SPP Iberia",
  description: "Headcount growth and voluntary, involuntary and total attrition of SPP Iberia by unit, level and country.",
};

export default function AttritionLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={null}>
      <AtShell>{children}</AtShell>
    </Suspense>
  );
}
