"use client";

import { longDate } from "@/lib/format";
import type { HcMeta } from "@/lib/hcplan";

export const SEGMENT_OPTIONS = [
  { value: "Total", label: "Total (the five segments)" },
  { value: "MU", label: "MU (SPP)" },
  { value: "ATC_ES", label: "ATC Spain" },
  { value: "ATC_PT", label: "ATC Portugal" },
  { value: "GO_ES", label: "GO Spain" },
  { value: "GO_PT", label: "GO Portugal" },
  { value: "BOSLAN", label: "ACN Construct (Boslan)" },
] as const;

/** «ATP export of 20 nov 2026 · actuals through Oct 2026, plan after that». */
export function sourceLine(meta: HcMeta): string {
  const through = meta.actuals_through ? `actuals through ${meta.actuals_through}, plan after that` : "plan only";
  return `ATP export of ${longDate(meta.as_of)} · ${through}`;
}

/** A small legend for the plan band of the charts. */
export function PlanNote({ meta }: { meta: HcMeta }) {
  return (
    <p className="mt-2 text-caption text-muted">
      The solid line is actuals{meta.actuals_through ? ` (through ${meta.actuals_through})` : ""}; the shaded band and the dashed line are the plan. In the export, Q3 and Q4
      come as quarter totals, not months.
    </p>
  );
}
