"use client";

import type { ReactNode } from "react";
import { AreaShell } from "@/components/shell/AreaShell";
import { AtFilters } from "@/components/shell/AtFilters";
import { AT_FILTER_KEYS } from "@/lib/attrition";

const BASE = "/attrition";
const NAV = [
  { href: BASE, label: "Overview" },
  { href: `${BASE}/ask`, label: "Ask" },
] as const;

export function AtShell({ children }: { children: ReactNode }) {
  return (
    <AreaShell
      name="Attrition"
      sub="SPP Iberia"
      icon="attrition"
      base={BASE}
      nav={NAV}
      layout="side"
      filters={<AtFilters />}
      carry={AT_FILTER_KEYS}
      footer="Local data: it does not leave this machine. Every figure is calculated by the engine from the HC & Attrition file; no names of people are kept."
    >
      {children}
    </AreaShell>
  );
}
