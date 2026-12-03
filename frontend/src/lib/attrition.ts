/** Types of the Attrition API (``/api/attrition/*``) and the filters kept in the URL. */
"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

export interface Window {
  /** Number of people who left. */
  n: number | null;
  /** Separations over the average active headcount (annualised for 1 and 3 months). */
  rate: number | null;
}

export interface AtRow {
  label: string;
  hc_begin: number | null;
  hc_end: number | null;
  monthly_growth: number | null;
  monthly_growth_pct: number | null;
  quarter_growth: number | null;
  quarter_growth_pct: number | null;
  year_growth: number | null;
  year_growth_pct: number | null;
  /** True when a level group is selected: the file gives no average headcount per level, so the rates are estimates. */
  estimated: boolean;
  avg_hc_1m: number | null;
  avg_hc_3m: number | null;
  avg_hc_12m: number | null;
  voluntary_1m: Window;
  voluntary_3m: Window;
  voluntary_12m: Window;
  involuntary_1m: Window;
  involuntary_3m: Window;
  involuntary_12m: Window;
  total_1m: Window;
  total_3m: Window;
  total_12m: Window;
}

export type AtKpi = Omit<AtRow, "label">;

export interface AtFilterValues {
  country: string | null;
  org2: string | null;
  org3: string | null;
  org4: string | null;
  org5: string | null;
  level: string | null;
}

export interface AttritionView {
  month: string;
  month_label: string;
  as_of: string;
  label: string;
  filters: AtFilterValues;
  kpi: AtKpi;
  levels: AtRow[];
  tables: {
    /** The next Org Unit level down from the selection (null at Org Unit 5). */
    children: { title: string | null; rows: AtRow[]; hidden_inside: boolean };
    country: { rows: AtRow[] };
  };
}

export interface AtOptions {
  countries: string[];
  org2: string[];
  org3: string[];
  org4: string[];
  org5: string[];
  levels: string[];
}

/** The filters of Attrition, in the URL so every sheet reads the same selection and every link keeps it. Each Org Unit level needs the one above. */
export const AT_ORG_KEYS = ["org2", "org3", "org4", "org5"] as const;
export const AT_FILTER_KEYS = ["country", ...AT_ORG_KEYS, "level"] as const;
export type AtFilterKey = (typeof AT_FILTER_KEYS)[number];

export function useAtFilters() {
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const values = Object.fromEntries(AT_FILTER_KEYS.map((k) => [k, search.get(k)])) as unknown as AtFilterValues;
  const set = useCallback(
    (changes: Partial<Record<AtFilterKey, string | null>>) => {
      const p = new URLSearchParams(search.toString());
      for (const [k, v] of Object.entries(changes)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      // changing an Org Unit level clears the ones below it, which were chosen inside it
      for (const k of Object.keys(changes)) {
        const i = (AT_ORG_KEYS as readonly string[]).indexOf(k);
        if (i >= 0) for (const lower of AT_ORG_KEYS.slice(i + 1)) if (!(lower in changes)) p.delete(lower);
      }
      const q = p.toString();
      router.replace(q ? `${pathname}?${q}` : pathname, { scroll: false });
    },
    [router, pathname, search],
  );
  return {
    values,
    /** What the API takes. */
    query: { ...values } as Record<string, string | null>,
    anyCut: AT_FILTER_KEYS.some((k) => !!values[k]),
    set,
  };
}
