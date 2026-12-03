"use client";

import { usePathname } from "next/navigation";
import { SEGMENT_OPTIONS } from "@/components/hcplan/shared";
import { FilterPanel } from "@/components/shell/FilterPanel";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useHcFilters } from "@/lib/hcfilters";
import type { OrgOptions } from "@/lib/hcplan";
import { useApi } from "@/lib/use-api";

/** Sheets that are cut their own way: the filters stay on screen (and in the links) but are inactive. */
const INACTIVE: Record<string, string> = {
  "/hc-plan/explore": "Explore has its own cuts (Org Unit, level group, country), so these filters do not apply here. They are kept for the other sheets.",
  "/hc-plan/ask": "Ask answers each question on its own, so these filters do not apply here. They are kept for the other sheets.",
};

/**
 * The filters of HC Plan, in the left column of every sheet: segment (the five added up, the MU, ATC, GO or ACN Construct (Boslan)),
 * Org Unit 2 > Org Unit 3 and the country: all of them cross, so each one narrows what the others offer. They drive the trajectory of the Summary
 * and the Evolution sheet.
 */
export function HcFilters() {
  const { values, any, set, clear } = useHcFilters();
  const pathname = usePathname();
  const org = useApi<OrgOptions>("/api/hcplan/org-options");
  const note = Object.entries(INACTIVE).find(([p]) => pathname.startsWith(p))?.[1] ?? null;
  const off = !!note;
  const canCountry = ["Total", "MU", "BOSLAN"].includes(values.segment);
  const bySeg = values.segment === "Total" ? null : org.data?.segments[values.segment];
  const org2Options = bySeg ? [bySeg.l2] : (org.data?.l2 ?? []);
  const org3Options = bySeg ? bySeg.l3 : values.org2 ? (org.data?.l3[values.org2] ?? []) : [];
  // choosing a segment keeps the Org Unit 2 / 3 that still belong to it
  const keepFor = (seg: string | null) => {
    const s = seg ? org.data?.segments[seg] : null;
    return s ? { org2: values.org2 === s.l2 ? values.org2 : null, unit: s.l3.includes(values.unit ?? "") ? values.unit : null } : {};
  };
  return (
    <FilterPanel onClear={any && !off ? clear : null} note={note}>
      <FilterSelect
        label="Segment"
        allLabel="Total (the five segments)"
        value={values.segment === "Total" ? null : values.segment}
        options={SEGMENT_OPTIONS.filter((o) => o.value !== "Total").map((o) => o.value)}
        off={off}
        onChange={(v) => set({ segment: v, ...keepFor(v), ...(v && !["MU", "BOSLAN"].includes(v) ? { country: null } : {}) })}
        labels={Object.fromEntries(SEGMENT_OPTIONS.map((o) => [o.value, o.label]))}
      />
      <FilterSelect label="Org Unit 2" allLabel="All Org Unit 2" value={values.org2} options={org2Options} off={off} onChange={(v) => set({ org2: v })} />
      {values.org2 || bySeg ? (
        <FilterSelect label="Org Unit 3" allLabel="All Org Unit 3" value={values.unit} options={org3Options} off={off} onChange={(v) => set({ unit: v })} />
      ) : null}
      <FilterSelect label="Management Level Group" allLabel="All Management Level Groups" value={values.level} options={org.data?.levels ?? []} off={off} onChange={(v) => set({ level: v })} />
      {canCountry ? <FilterSelect label="Country" allLabel="All countries" value={values.country} options={["Spain", "Portugal", "Andorra"]} off={off} onChange={(v) => set({ country: v })} /> : null}
    </FilterPanel>
  );
}
