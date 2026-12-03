"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";
import type { Query } from "./api";
import { FILTER_KEYS } from "./filters";
import { snapshotReplaceQuery } from "./snapshotnav";
import type { Period } from "./types";

type Extra = Record<string, string | null | undefined>;

export interface CutState {
  period: Period;
  /** Selected cut (YYYY-MM-DD) or null for "the latest". */
  asOf: string | null;
  /** Query for API calls that take period and cut. */
  query: Query;
  /** Link to `path` keeping the period and the cut (the URL is the single source of truth). */
  href: (path: string, extra?: Extra) => string;
  /** Change the period / cut / any param of the current page. Empty or null values remove the param. */
  update: (changes: Extra) => void;
}

export function parsePeriod(v: string | null): Period {
  return v === "QTD" || v === "YTD" ? v : "PTD";
}

/** Period and cut live in the URL, so every view is shareable and the browser's back button works. */
export function useCut(): CutState {
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const period = parsePeriod(search.get("period"));
  const asOf = search.get("as_of");

  const href = useCallback(
    (path: string, extra: Extra = {}) => {
      const p = new URLSearchParams();
      p.set("period", period);
      if (asOf) p.set("as_of", asOf);
      for (const k of FILTER_KEYS) {
        // the filters of the left column follow every link, so a sheet opens on the selection you were looking at
        const v = search.get(k);
        if (v) p.set(k, v);
      }
      for (const [k, v] of Object.entries(extra)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      return `${path}?${p.toString()}`;
    },
    [period, asOf, search],
  );

  const update = useCallback(
    (changes: Extra) => {
      const p = new URLSearchParams(search.toString());
      for (const [k, v] of Object.entries(changes)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      // en la copia congelada no navega el router: recarga la pantalla con la query nueva (ver `snapshotnav`)
      if (snapshotReplaceQuery(p.toString())) return;
      router.replace(`${pathname}?${p.toString()}`, { scroll: false });
    },
    [router, pathname, search],
  );

  return { period, asOf, query: { period, as_of: asOf }, href, update };
}
