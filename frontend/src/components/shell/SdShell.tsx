"use client";

import type { ReactNode } from "react";
import { AreaShell } from "@/components/shell/AreaShell";
import { SdFilters } from "@/components/shell/SdFilters";
import { SD_FILTER_KEYS } from "@/lib/supply";

const BASE = "/supply-demand";
const NAV = [
  { href: BASE, label: "Supply Detail" },
  { href: `${BASE}/demand`, label: "Demand Detail" },
  { href: `${BASE}/ask`, label: "Ask" },
] as const;

export function SdShell({ children }: { children: ReactNode }) {
  return (
    <AreaShell
      name="Supply & Demand"
      sub="SPP Iberia"
      icon="supply-demand"
      base={BASE}
      nav={NAV}
      layout="side"
      filters={<SdFilters />}
      carry={SD_FILTER_KEYS}
      footer="Local data: it does not leave this machine. Every figure is calculated by the engine from the monthly Availability and Demand files."
    >
      {children}
    </AreaShell>
  );
}
