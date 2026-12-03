"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";
import type { Query } from "./api";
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

/**
 * El portal es UN ÁREA del hub (ADR-0049): todas sus pantallas cuelgan de aquí. Las páginas siguen escribiendo rutas
 * relativas al área —`/foco`, `/horas`, y `/` para el resumen— y es `href()` quien pone el prefijo, así que mover el
 * área de sitio es una línea y no cuarenta sitios distintos.
 */
export const AREA = "/chargeability";

/**
 * Las claves del PERÍMETRO COMPARTIDO (ADR-0050): el nodo del árbol y los cinco filtros que se le acumulan.
 *
 * Viajan con cada enlace entre secciones, igual que el periodo y el corte. Antes no lo hacían, así que pasar de Foco
 * al Resumen devolvía a Iberia entera y había que volver a elegir; y como las dos pantallas llamaban «l3» y «path» a
 * lo mismo, ni siquiera se podían copiar de una a otra.
 */
export const PERIMETER_KEYS = ["path", "level", "country", "mgmt_level", "job_family", "industry"] as const;
export type PerimeterKey = (typeof PERIMETER_KEYS)[number];

/** `/foco` → `/chargeability/foco`, y `/` → `/chargeability`. */
export function areaPath(path: string): string {
  return path === "/" ? AREA : `${AREA}${path}`;
}

export function parsePeriod(v: string | null): Period {
  return v === "QTD" ? "QTD" : "PTD";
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
      // El perímetro viaja con el enlace: cambiar de sección no es cambiar de perímetro.
      for (const k of PERIMETER_KEYS) {
        const v = search.get(k);
        if (v) p.set(k, v);
      }
      for (const [k, v] of Object.entries(extra)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      return `${areaPath(path)}?${p.toString()}`;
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
      router.replace(`${pathname}?${p.toString()}`, { scroll: false });
    },
    [router, pathname, search],
  );

  return { period, asOf, query: { period, as_of: asOf }, href, update };
}
