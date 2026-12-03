"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

import { snapshotReplaceQuery } from "./snapshotnav";

/**
 * Los filtros de un área viven en la URL, y esto es lo único que sabe moverlos: leerlos, cambiarlos y, al cambiar uno,
 * soltar lo que solo existía dentro de él.
 *
 * Cada área lo tenía escrito por su cuenta —Cargable, HC Plan, Talent, Attrition y Supply: cinco copias de la misma
 * cascada— y en cada una acababa en un sitio distinto: dentro del `set` en Attrition, en cada select en Talent y en
 * Supply («al cambiar el L1, pon el L2 y el L3 a null»), que es donde se olvida. Olvidarlo no rompe la pantalla: la
 * deja enseñando una unidad dentro de un padre que ya no está seleccionado.
 */

/** Lo que un filtro ARRASTRA consigo al cambiar: las claves cuyas opciones solo existen dentro de él. */
export type Cascade<K extends string> = (key: K) => readonly K[];

/** La cascada de un escalafón (Org Unit L1 > L2 > L3…): elegir un nivel suelta los de debajo, que se eligieron dentro
 *  de él. Una clave que no está en el escalafón no arrastra nada. */
export function nested<K extends string>(ladder: readonly K[]): Cascade<K> {
  return (key) => {
    const i = ladder.indexOf(key);
    return i < 0 ? [] : ladder.slice(i + 1);
  };
}

/** Escribe unos cambios en una query y suelta lo que arrastran. Un valor vacío o nulo quita el parámetro. Lo que el
 *  propio cambio nombra manda sobre la cascada: un servicio elegido desde un L4 añade el L3 sin perder ese L4. */
export function applyFilters<K extends string>(p: URLSearchParams, changes: Partial<Record<K, string | null>>, cascade?: Cascade<K>): URLSearchParams {
  const keys = Object.keys(changes) as K[];
  for (const k of keys) {
    const v = changes[k];
    if (v) p.set(k, v);
    else p.delete(k);
  }
  if (cascade) for (const k of keys) for (const lower of cascade(k)) if (!(lower in changes)) p.delete(lower);
  return p;
}

export interface UrlFilters<K extends string> {
  /** Lo que cada clave vale en la URL, o null. */
  values: Record<K, string | null>;
  /** Si hay alguna puesta. */
  any: boolean;
  /** Cambia las que se le digan —y suelta lo que arrastran— sin tocar el resto de la URL (periodo, corte, mes). */
  set: (changes: Partial<Record<K, string | null>>) => void;
  /** Las quita todas. */
  clear: () => void;
}

/** `keys` y `cascade` tienen que ser constantes del módulo, no literales escritos en el render: son dependencias del
 *  `set` memorizado y uno nuevo en cada vuelta lo deshace. */
export function useUrlFilters<K extends string>(keys: readonly K[], cascade?: Cascade<K>): UrlFilters<K> {
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const values = Object.fromEntries(keys.map((k) => [k, search.get(k)])) as Record<K, string | null>;
  const set = useCallback(
    (changes: Partial<Record<K, string | null>>) => {
      const q = applyFilters(new URLSearchParams(search.toString()), changes, cascade).toString();
      // en la copia congelada no navega el router: recarga la pantalla con la query nueva (ver `snapshotnav`)
      if (snapshotReplaceQuery(q)) return;
      router.replace(q ? `${pathname}?${q}` : pathname, { scroll: false });
    },
    [router, pathname, search, cascade],
  );
  const clear = useCallback(() => set(Object.fromEntries(keys.map((k) => [k, null])) as Partial<Record<K, string | null>>), [set, keys]);
  return { values, any: keys.some((k) => !!values[k]), set, clear };
}
