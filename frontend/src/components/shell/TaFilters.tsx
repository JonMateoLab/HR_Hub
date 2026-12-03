"use client";

import { usePathname } from "next/navigation";
import { ASK_NOTE, FilterPanel } from "@/components/shell/FilterPanel";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useTaFilters, type TaOptions } from "@/lib/talent";
import { useApi } from "@/lib/use-api";

/** The filters of Talent Acquisition, in the left column of every sheet: Org Unit L1 > L2 > L3, country and level. */
export function TaFilters() {
  const { values, any, set, clear } = useTaFilters();
  const pathname = usePathname();
  const opts = useApi<TaOptions>("/api/talent/options", { l1: values.l1, l2: values.l2 });
  const off = pathname.startsWith("/talent-acquisition/ask");
  const levelLabels = Object.fromEntries((opts.data?.levels ?? []).map((l) => [l, l.replace(/^\d+-/, "")]));
  return (
    <FilterPanel onClear={any && !off ? clear : null} note={off ? ASK_NOTE : null}>
      <FilterSelect label="Org Unit L1" allLabel="All Org Unit L1" value={values.l1} options={opts.data?.l1 ?? []} off={off} onChange={(v) => set({ l1: v })} />
      <FilterSelect label="Org Unit L2" allLabel="All Org Unit L2" value={values.l2} options={opts.data?.l2 ?? []} off={off} onChange={(v) => set({ l2: v })} />
      <FilterSelect label="Org Unit L3" allLabel="All units" value={values.unit} options={opts.data?.units ?? []} off={off} onChange={(v) => set({ unit: v })} />
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={opts.data?.countries ?? []} off={off} onChange={(v) => set({ country: v })} />
      <FilterSelect label="Management level" allLabel="All levels" value={values.level} options={opts.data?.levels ?? []} labels={levelLabels} off={off} onChange={(v) => set({ level: v })} />
    </FilterPanel>
  );
}
