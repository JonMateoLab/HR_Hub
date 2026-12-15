"use client";

import { SNAPSHOT, snapshotRoot } from "./api";

/**
 * Moverse por una copia congelada publicada en Tile.
 *
 * Tile sirve el paquete bajo un prefijo que nadie conoce al construirlo (`/view/<slug>/`) y reescribe los enlaces del
 * HTML que entrega, pero el router de Next no sabe nada de ese prefijo: intercepta el clic y navega a la ruta que
 * conoce («/chargeability»), que fuera del prefijo no existe. Comprobado: la portada carga y el primer enlace da 404.
 *
 * Así que en la copia congelada no navega el router: cada enlace es una carga de página entera a la URL ya
 * prefijada, y cada cambio de filtro o de periodo es una recarga con la query nueva. Es más lento que el portal vivo
 * —no hay motor detrás, cada pantalla sale de ficheros— y a cambio funciona igual esté publicada donde esté.
 *
 * Y como son cargas de página entera, la dirección tiene que ser la de un FICHERO. Tile sirve ficheros, no
 * carpetas: pedirle «/view/<slug>/chargeability/» le devuelve «Not Found» aunque el paquete lleve dentro
 * «chargeability/index.html». La portada engaña porque es el index.html de la raíz, el único que sirve sin que
 * se lo pidan por su nombre, así que la copia parece entera y se cae en el primer clic. Comprobado en el tile
 * real: «…/chargeability/» da Not Found y «…/chargeability/index.html» abre bien. Por eso `toFile`.
 *
 * Un servidor de prueba que resuelva el índice de un directorio por su cuenta NO ve este fallo (`serve-snapshot`
 * no lo hace, a propósito).
 *
 * Nada de esto se ejecuta en el portal vivo: `SNAPSHOT` es falso y los dos ayudantes devuelven `false`.
 */

/** El prefijo bajo el que está publicada la copia, con la barra final. En local es `/`. */
function basePath(): string {
  try {
    return new URL(snapshotRoot()).pathname;
  } catch {
    return "/";
  }
}

/** La ruta del FICHERO que hay que pedir. Tile no resuelve el índice de una carpeta: «/x/» no existe para él y
 *  «/x/index.html» sí. La raíz del tile se deja como está, que esa sí la sirve sola. */
export function toFile(pathname: string): string {
  if (pathname === basePath()) return pathname;
  const last = pathname.slice(pathname.lastIndexOf("/") + 1);
  if (last.includes(".")) return pathname; // ya apunta a un fichero
  return pathname.endsWith("/") ? pathname + "index.html" : pathname + "/index.html";
}

/** Una ruta de la aplicación, puesta bajo el prefijo. Una que ya lo lleva se deja como está. */
export function snapshotHref(path: string): string {
  const base = basePath();
  if (!path.startsWith("/")) return path;
  return path.startsWith(base) ? path : base + path.slice(1);
}

/**
 * Cambia la query de la pantalla actual recargando la página. Devuelve `false` en el portal vivo, para que quien
 * llama siga con `router.replace`.
 */
export function snapshotReplaceQuery(query: string): boolean {
  if (!SNAPSHOT || typeof window === "undefined") return false;
  const url = new URL(window.location.href);
  url.pathname = toFile(url.pathname);
  url.search = query;
  window.location.assign(url.toString());
  return true;
}

/** Instala el secuestro del clic en los enlaces. Devuelve cómo deshacerlo. */
export function installSnapshotLinks(): () => void {
  const onClick = (e: MouseEvent) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const target = e.target as Element | null;
    const a = target?.closest?.("a[href]") as HTMLAnchorElement | null;
    if (!a || a.hasAttribute("download") || (a.target && a.target !== "_self")) return;
    const raw = a.getAttribute("href") ?? "";
    if (!raw || raw.startsWith("#") || /^[a-z]+:/i.test(raw)) return;
    const url = raw.startsWith("/")
      ? new URL(snapshotHref(raw), window.location.origin)
      : new URL(raw, document.baseURI);
    if (url.origin !== window.location.origin) return;
    url.pathname = toFile(url.pathname);
    // antes de que el router de Next vea el clic
    e.preventDefault();
    e.stopPropagation();
    window.location.assign(url.toString());
  };
  document.addEventListener("click", onClick, true);
  return () => document.removeEventListener("click", onClick, true);
}
