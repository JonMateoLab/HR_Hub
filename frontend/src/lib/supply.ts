/** Types of the Supply & Demand API (``/api/supply/*``) and the filters kept in the URL. */
"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

export interface SupplyRow {
  label: string;
  hc: number;
  now: number;
  coming: number;
  total: number;
  pct: number | null;
  lta: number;
  lta_pct: number | null;
  children?: SupplyRow[];
}

export interface SupplyPoint extends SupplyRow {
  month: string;
  as_of: string;
}

export interface SupplyView {
  month: string;
  month_label: string;
  as_of: string;
  requested: string | null;
  label: string;
  filters: { country: string | null; l3: string | null; level: string | null };
  kpi: SupplyRow;
  by_level: SupplyRow[];
  unit_title: string;
  by_unit: SupplyRow[];
  by_country: SupplyRow[];
  trend: SupplyPoint[];
}

export interface DemandRow {
  label: string;
  open: number;
  sold: number;
  not_sold: number;
  sold_pct: number | null;
  overdue: number;
  overdue_pct: number | null;
  on_hold: number;
  children?: DemandRow[];
}

export interface DemandKpi extends DemandRow {
  overdue_state: "ok" | "watch" | "alert";
  roles: number;
}

export interface DemandPoint {
  month: string;
  label: string;
  sold: number;
  not_sold: number;
  /** "history": read off the old dashboard (approximate); "files": calculated from a monthly file. */
  source: "history" | "files";
}

export interface DemandView {
  month: string;
  month_label: string;
  as_of: string;
  requested: string | null;
  label: string;
  filters: { country: string | null; l3: string | null; level: string | null };
  kpi: DemandKpi;
  by_unit: DemandRow[];
  by_level: DemandRow[];
  by_country: DemandRow[];
  clients: DemandRow[];
  statuses: { label: string; roles: number }[];
  trend: DemandPoint[];
  trend_note: string;
}

export interface SdMeta {
  months: { key: string; label: string }[];
  latest: string | null;
  supply_months: string[];
  demand_months: string[];
  files: { kind: string; name: string; month: string; as_of: string; rows: number }[];
  history_note: string;
  overdue_target: number;
  overdue_alert: number;
}

export interface SdOptions {
  units: string[];
  countries: string[];
  levels: string[];
}

/** The filters of Supply & Demand, in the URL so every sheet reads the same selection and every link keeps it. */
export const SD_FILTER_KEYS = ["month", "unit", "country", "level"] as const;
export type SdFilterKey = (typeof SD_FILTER_KEYS)[number];

export function useSdFilters() {
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const values = {
    month: search.get("month"),
    unit: search.get("unit"),
    country: search.get("country"),
    level: search.get("level"),
  };
  const set = useCallback(
    (changes: Partial<Record<SdFilterKey, string | null>>) => {
      const p = new URLSearchParams(search.toString());
      for (const [k, v] of Object.entries(changes)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      const q = p.toString();
      router.replace(q ? `${pathname}?${q}` : pathname, { scroll: false });
    },
    [router, pathname, search],
  );
  return {
    values,
    /** What the API takes. */
    query: { month: values.month, l3: values.unit, country: values.country, level: values.level },
    anyCut: !!(values.unit || values.country || values.level),
    set,
  };
}
