"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

/** The filters of HC Plan, in the URL so every sheet reads the same selection and every link keeps it. */
export const HC_FILTER_KEYS = ["segment", "org2", "unit", "level", "country"] as const;
export type HcFilterKey = (typeof HC_FILTER_KEYS)[number];

export interface HcFilters {
  /** Total (the five segments added), MU, ATC_ES, BOSLAN... Default Total. Org Unit 2 / 3 and country narrow it (they cross with it). */
  segment: string;
  /** Org Unit 2: SPP, Technology or Industry and Process. */
  org2: string | null;
  /** Org Unit 3, inside the segment or the Org Unit 2 chosen. */
  unit: string | null;
  /** Management Level Group. */
  level: string | null;
  country: string | null;
}

export function useHcFilters(): {
  values: HcFilters;
  query: { segment: string; l2: string | null; l3: string | null; mlg: string | null; country: string | null };
  any: boolean;
  set: (changes: Partial<Record<HcFilterKey, string | null>>) => void;
} {
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const org2 = search.get("org2");
  const segment = search.get("segment") ?? "Total";
  const canCountry = ["Total", "MU", "BOSLAN"].includes(segment);
  const values: HcFilters = {
    segment,
    org2,
    unit: search.get("unit"),
    level: search.get("level"),
    country: canCountry ? search.get("country") : null,
  };
  const set = useCallback(
    (changes: Partial<Record<HcFilterKey, string | null>>) => {
      const p = new URLSearchParams(search.toString());
      for (const [k, v] of Object.entries(changes)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      router.replace(`${pathname}?${p.toString()}`, { scroll: false });
    },
    [router, pathname, search],
  );
  return {
    values,
    query: { segment: values.segment, l2: values.org2, l3: values.unit, mlg: values.level, country: values.country },
    any: values.segment !== "Total" || !!values.org2 || !!values.unit || !!values.level || !!values.country,
    set,
  };
}
