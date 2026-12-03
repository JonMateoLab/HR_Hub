"use client";

import type { ReactNode } from "react";
import { AreaShell } from "@/components/shell/AreaShell";
import { ChargeabilityFilters } from "@/components/shell/ChargeabilityFilters";
import { SelectionBar } from "@/components/shell/Selection";
import { Segmented } from "@/components/ui/Controls";
import { SNAPSHOT } from "@/lib/api";
import { useCut } from "@/lib/cut";
import { longDate } from "@/lib/format";
import type { Cuts, Period } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const BASE = "/chargeability";
const NAV = [
  { href: BASE, label: "Summary" },
  { href: `${BASE}/focus`, label: "Focus", also: [`${BASE}/hours`] },
  { href: `${BASE}/analysis`, label: "Analysis" },
  { href: `${BASE}/ask`, label: "Ask" },
] as const;

/** Period and cut live in the URL: this bar only edits it. The cut list is the one the engine actually holds. */
function Controls() {
  const { period, asOf, update } = useCut();
  const cuts = useApi<Cuts>("/api/cargable/cuts");
  const list = [...(cuts.data?.cuts ?? [])].reverse();
  const latest = list[0]?.as_of ?? null;
  return (
    <div className="mb-4 flex flex-col gap-3 border-b border-hairline pb-4">
      <Segmented<Period>
        label="Period"
        value={period}
        onChange={(v) => update({ period: v })}
        options={[
          { value: "PTD", label: "PTD", title: "Period to date: the current period, between cuts" },
          { value: "QTD", label: "QTD", title: "Quarter to date: the accumulated quarter" },
          // el ejercicio no viene en el extracto: se encadena con los cortes guardados y cada pantalla lo dice (ADR-0052)
          { value: "YTD", label: "YTD", title: "Year to date: the fiscal year, chained by this portal from the stored cuts" },
        ]}
      />
      {/* A frozen copy holds one cut: offering the other four would promise figures that are not in it. */}
      <label className="flex flex-col gap-1 text-caption text-muted">
        Cut
        <select
          aria-label="Data cut"
          value={asOf ?? ""}
          onChange={(e) => update({ as_of: e.target.value || null })}
          disabled={SNAPSHOT || list.length === 0}
          title={SNAPSHOT ? "This frozen copy holds one cut" : undefined}
          className="h-9 w-full rounded-md border border-border bg-surface px-2 text-body text-ink disabled:opacity-60"
        >
          <option value="">{latest ? `Latest · ${longDate(latest)}` : "Latest"}</option>
          {list.map((c) => (
            <option key={c.as_of} value={c.as_of}>
              {longDate(c.as_of)}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <AreaShell
      name="Chargeability Monitor"
      sub="Iberia"
      icon="chargeability"
      base={BASE}
      nav={NAV}
      keepCut
      filters={
        <>
          <Controls />
          <ChargeabilityFilters />
        </>
      }
      footer="Local data: it does not leave this machine. Every figure is calculated by the engine; alert thresholds are provisional."
    >
      {/* what you are looking at goes above the sheet's own title, the same on every sheet */}
      <SelectionBar />
      {children}
    </AreaShell>
  );
}
