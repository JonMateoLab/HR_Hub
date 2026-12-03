"use client";

import { usePathname } from "next/navigation";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useTaFilters, type TaOptions } from "@/lib/talent";
import { useApi } from "@/lib/use-api";

/** Ask answers each question on its own, so the filters stay on screen (and in the links) but are inactive there. */
const ASK_NOTE = "Ask answers each question on its own, so these filters do not apply here. They are kept for the other sheets.";

/** The filters of Talent Acquisition, in the left column of every sheet: Org Unit L1 > L2 > L3, country and level. */
export function TaFilters() {
  const { values, anyCut, set } = useTaFilters();
  const pathname = usePathname();
  const opts = useApi<TaOptions>("/api/talent/options", { l1: values.l1, l2: values.l2 });
  const off = pathname.startsWith("/talent-acquisition/ask");
  const levelLabels = Object.fromEntries((opts.data?.levels ?? []).map((l) => [l, l.replace(/^\d+-/, "")]));
  return (
    <div role="group" aria-label="Filters" className="grid grid-cols-2 gap-3 lg:grid-cols-1">
      <p className="eyebrow col-span-full">Filters</p>
      <FilterSelect label="Org Unit L1" allLabel="All Org Unit L1" value={values.l1} options={opts.data?.l1 ?? []} off={off} onChange={(v) => set({ l1: v, l2: null, unit: null })} />
      <FilterSelect label="Org Unit L2" allLabel="All Org Unit L2" value={values.l2} options={opts.data?.l2 ?? []} off={off} onChange={(v) => set({ l2: v, unit: null })} />
      <FilterSelect label="Org Unit L3" allLabel="All units" value={values.unit} options={opts.data?.units ?? []} off={off} onChange={(v) => set({ unit: v })} />
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={opts.data?.countries ?? []} off={off} onChange={(v) => set({ country: v })} />
      <FilterSelect label="Management level" allLabel="All levels" value={values.level} options={opts.data?.levels ?? []} labels={levelLabels} off={off} onChange={(v) => set({ level: v })} />
      {anyCut && !off ? (
        <button
          type="button"
          onClick={() => set({ l1: null, l2: null, unit: null, country: null, level: null })}
          className="col-span-full inline-flex h-9 items-center justify-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken"
        >
          Clear filters
        </button>
      ) : null}
      {off ? (
        <p role="note" className="col-span-full text-caption text-muted">
          {ASK_NOTE}
        </p>
      ) : null}
    </div>
  );
}
