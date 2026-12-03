"use client";

import { useSearchParams } from "next/navigation";

/** The filters of the Chargeability sheets. They live in the URL, so every sheet reads the same selection and every link keeps it. */
export const ORG = ["l3", "l4", "l5", "l6"] as const;
export type OrgKey = (typeof ORG)[number];
export type FilterKey = "country" | "level" | OrgKey;
/** Every URL parameter that is a filter, in the order the left column shows them. */
export const FILTER_KEYS: readonly FilterKey[] = ["country", ...ORG, "level"];

export interface Filters {
  country: string | null;
  /** Management Level Group. */
  level: string | null;
  l3: string | null;
  l4: string | null;
  l5: string | null;
  l6: string | null;
}

/** The levels below an Org Unit filter: choosing one clears them (their options depend on it). */
export const deeperThan = (key: OrgKey) => ORG.slice(ORG.indexOf(key) + 1);
/** What to pass to `cut.update` to remove every filter. */
export const NO_FILTERS: Record<FilterKey, null> = { country: null, level: null, l3: null, l4: null, l5: null, l6: null };

export function readFilters(search: { get: (k: string) => string | null }): Filters {
  return { country: search.get("country"), level: search.get("level"), l3: search.get("l3"), l4: search.get("l4"), l5: search.get("l5"), l6: search.get("l6") };
}

/** The selection of the URL, as values and as the query the API takes. */
export function useFilters(): { values: Filters; query: Filters; any: boolean } {
  const search = useSearchParams();
  const values = readFilters(search);
  return { values, query: values, any: FILTER_KEYS.some((k) => values[k]) };
}

/** URL of `pathname` with one filter changed. Org filters clear the ones below them unless `keepDeeper` (a service chosen from an
 *  L4 that was picked on its own keeps that L4). Period, cut and the other filters stay. */
export function filterHref(pathname: string, search: URLSearchParams | { toString: () => string }, key: FilterKey, value: string | null, keepDeeper = false): string {
  const p = new URLSearchParams(search.toString());
  if (value) p.set(key, value);
  else p.delete(key);
  if (key !== "country" && key !== "level" && !keepDeeper) for (const k of deeperThan(key)) p.delete(k);
  return `${pathname}?${p.toString()}`;
}

/** Las dos dimensiones que son un ESCALAFÓN: el servidor ya las manda por senioridad (`views.sort_rows`, ADR-0045) y la tabla no
 *  las reordena, que si no el servidor ordena y el cliente deshace. El resto de tablas sí arrancan por tamaño. */
export const LADDER_DIMS = ["level", "mgmt_level"];
export const isLadder = (kind: string | undefined): boolean => LADDER_DIMS.includes(kind ?? "");

/** Where a click on a row goes: that row as a filter (an Org Unit, a level group or a country). Other cuts (Management Level, job
 *  family, industry) have no filter, and neither do «(direct)», «(no data)» or a total. An L4 chosen on its own lists services:
 *  choosing one adds the L3 and keeps the L4. */
export function rowFilterHref(pathname: string, search: URLSearchParams | { toString: () => string }, kind: string, label: string): string | null {
  if (label.startsWith("(") || label.startsWith("Total ")) return null;
  const key: FilterKey | null = kind === "l3" || kind === "l4" || kind === "l5" || kind === "l6" ? kind : kind === "level" ? "level" : kind === "country" ? "country" : null;
  return key ? filterHref(pathname, search, key, label, kind === "l3") : null;
}
