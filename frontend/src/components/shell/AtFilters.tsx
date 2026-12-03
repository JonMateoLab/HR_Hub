"use client";

import { usePathname } from "next/navigation";
import { ASK_NOTE, FilterPanel } from "@/components/shell/FilterPanel";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useAtFilters, type AtOptions } from "@/lib/attrition";
import { useApi } from "@/lib/use-api";

/**
 * The filters of Attrition, in the left column: country, the Org Unit levels (2 > 3 > 4 > 5, each one appears once the one above is
 * chosen and offers what lies inside it) and level group. All of them cross. There is a single file, so no period filter.
 */
export function AtFilters() {
  const { values, any, set, clear } = useAtFilters();
  const pathname = usePathname();
  const opts = useApi<AtOptions>("/api/attrition/options", { country: values.country, org2: values.org2, org3: values.org3, org4: values.org4 });
  const off = pathname.startsWith("/attrition/ask");
  const o = opts.data;
  return (
    <FilterPanel onClear={any && !off ? clear : null} note={off ? ASK_NOTE : null}>
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={o?.countries ?? []} off={off} onChange={(v) => set({ country: v })} />
      <FilterSelect label="Org Unit 2" allLabel="All Org Unit 2" value={values.org2} options={o?.org2 ?? []} off={off} onChange={(v) => set({ org2: v })} />
      {values.org2 ? <FilterSelect label="Org Unit 3" allLabel="All Org Unit 3" value={values.org3} options={o?.org3 ?? []} off={off} onChange={(v) => set({ org3: v })} /> : null}
      {values.org3 ? <FilterSelect label="Org Unit 4" allLabel="All Org Unit 4" value={values.org4} options={o?.org4 ?? []} off={off} onChange={(v) => set({ org4: v })} /> : null}
      {values.org4 ? <FilterSelect label="Org Unit 5" allLabel="All Org Unit 5" value={values.org5} options={o?.org5 ?? []} off={off} onChange={(v) => set({ org5: v })} /> : null}
      <FilterSelect label="Level group" allLabel="All levels" value={values.level} options={o?.levels ?? []} off={off} onChange={(v) => set({ level: v })} />
    </FilterPanel>
  );
}
