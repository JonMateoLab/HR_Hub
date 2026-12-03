"use client";

import type { ReactNode } from "react";
import { AreaShell } from "@/components/shell/AreaShell";
import { HcFilters } from "@/components/shell/HcFilters";
import { HC_FILTER_KEYS } from "@/lib/hcfilters";

const BASE = "/hc-plan";
const NAV = [
  { href: BASE, label: "Summary" },
  { href: `${BASE}/evolution`, label: "Evolution" },
  { href: `${BASE}/current`, label: "Current" },
  { href: `${BASE}/explore`, label: "Explore" },
  { href: `${BASE}/ask`, label: "Ask" },
] as const;

export function HcShell({ children }: { children: ReactNode }) {
  return (
    <AreaShell
      name="HC Plan"
      sub="SPP Iberia"
      icon="hc-plan"
      base={BASE}
      nav={NAV}
      layout="side"
      filters={<HcFilters />}
      carry={HC_FILTER_KEYS}
      footer="Local data: it does not leave this machine. Every figure is calculated by the engine from the ATP export; the plan after the last actual month is a forecast."
    >
      {children}
    </AreaShell>
  );
}
