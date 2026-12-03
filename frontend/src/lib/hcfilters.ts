"use client";

import { nested, useUrlFilters } from "./urlfilters";

/** The filters of HC Plan, in the URL so every sheet reads the same selection and every link keeps it. */
export const HC_FILTER_KEYS = ["segment", "org2", "unit", "level", "country"] as const;
export type HcFilterKey = (typeof HC_FILTER_KEYS)[number];
/** Org Unit 2 > Org Unit 3: la unidad se eligió dentro de su Org Unit 2, así que cambiar el de arriba la suelta. */
const HC_CASCADE = nested<HcFilterKey>(["org2", "unit"]);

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
  clear: () => void;
} {
  const { values, set, clear } = useUrlFilters(HC_FILTER_KEYS, HC_CASCADE);
  // sin segmento se mira el Total (los cinco sumados), y el país solo lo reparte el fichero en algunos
  const segment = values.segment ?? "Total";
  const canCountry = ["Total", "MU", "BOSLAN"].includes(segment);
  const v: HcFilters = { segment, org2: values.org2, unit: values.unit, level: values.level, country: canCountry ? values.country : null };
  return {
    values: v,
    query: { segment: v.segment, l2: v.org2, l3: v.unit, mlg: v.level, country: v.country },
    any: v.segment !== "Total" || !!v.org2 || !!v.unit || !!v.level || !!v.country,
    set,
    clear,
  };
}
