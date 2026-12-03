"use client";

import { usePathname } from "next/navigation";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { AT_FILTER_KEYS, useAtFilters, type AtOptions } from "@/lib/attrition";
import { useApi } from "@/lib/use-api";

/** Ask answers each question on its own, so the filters stay on screen (and in the links) but are inactive there. */
const ASK_NOTE = "Ask answers each question on its own, so these filters do not apply here. They are kept for the other sheets.";

/**
 * The filters of Attrition, in the left column: country, the Org Unit levels (2 > 3 > 4 > 5, each one appears once the one above is
 * chosen and offers what lies inside it) and level group. All of them cross. There is a single file, so no period filter.
 */
export function AtFilters() {
  const { values, anyCut, set } = useAtFilters();
  const pathname = usePathname();
  const opts = useApi<AtOptions>("/api/attrition/options", { country: values.country, org2: values.org2, org3: values.org3, org4: values.org4 });
  const off = pathname.startsWith("/attrition/ask");
  const o = opts.data;
  return (
    <div role="group" aria-label="Filters" className="grid grid-cols-2 gap-3 lg:grid-cols-1">
      <p className="eyebrow col-span-full">Filters</p>
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={o?.countries ?? []} off={off} onChange={(v) => set({ country: v })} />
      <FilterSelect label="Org Unit 2" allLabel="All Org Unit 2" value={values.org2} options={o?.org2 ?? []} off={off} onChange={(v) => set({ org2: v })} />
      {values.org2 ? <FilterSelect label="Org Unit 3" allLabel="All Org Unit 3" value={values.org3} options={o?.org3 ?? []} off={off} onChange={(v) => set({ org3: v })} /> : null}
      {values.org3 ? <FilterSelect label="Org Unit 4" allLabel="All Org Unit 4" value={values.org4} options={o?.org4 ?? []} off={off} onChange={(v) => set({ org4: v })} /> : null}
      {values.org4 ? <FilterSelect label="Org Unit 5" allLabel="All Org Unit 5" value={values.org5} options={o?.org5 ?? []} off={off} onChange={(v) => set({ org5: v })} /> : null}
      <FilterSelect label="Level group" allLabel="All levels" value={values.level} options={o?.levels ?? []} off={off} onChange={(v) => set({ level: v })} />
      {anyCut && !off ? (
        <button
          type="button"
          onClick={() => set(Object.fromEntries(AT_FILTER_KEYS.map((k) => [k, null])))}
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
