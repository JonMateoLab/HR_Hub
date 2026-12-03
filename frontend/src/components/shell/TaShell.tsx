"use client";

import type { ReactNode } from "react";
import { AreaShell } from "@/components/shell/AreaShell";
import { TaFilters } from "@/components/shell/TaFilters";
import { TA_FILTER_KEYS } from "@/lib/talent";

const BASE = "/talent-acquisition";
const NAV = [
  { href: BASE, label: "Recruiting" },
  { href: `${BASE}/partners`, label: "Partners" },
  { href: `${BASE}/ask`, label: "Ask" },
] as const;

export function TaShell({ children }: { children: ReactNode }) {
  return (
    <AreaShell
      name="Talent Acquisition"
      sub="SPP Iberia"
      icon="talent-acquisition"
      base={BASE}
      nav={NAV}
      layout="side"
      filters={<TaFilters />}
      carry={TA_FILTER_KEYS}
      footer="Local data: it does not leave this machine. Every figure is calculated by the engine from the monthly Recruiting file; no names of people are kept."
    >
      {children}
    </AreaShell>
  );
}
