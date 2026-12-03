"use client";

import { useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Los dos huecos que reserva `AppShell`: el del lateral (desde `lg`) y el de debajo del contenido (en un móvil, donde
 * el lateral es cabecera y el panel delante de las cifras dejaba ~1.200 px que atravesar antes de ver la primera).
 */
export const SIDE_PANEL_ID = "panel-lateral";
export const SIDE_PANEL_MOBILE_ID = "panel-lateral-movil";
/** El mismo corte con el que el armazón pasa de cabecera a columna (la `lg` de Tailwind). */
const WIDE = "(min-width: 64rem)";

/**
 * Lo que una página pone en el lateral: su perímetro, sus filtros y sus cifras de cabecera.
 *
 * Va por portal y no por props para que el lateral sea de quien está dentro de él: la página sigue siendo dueña de su
 * estado y de sus enlaces, y `AppShell` no tiene que saber nada de Foco. Hasta que el hueco existe en el DOM no pinta
 * nada, así que el servidor nunca manda este bloque duplicado.
 *
 * El ancho decide a CUÁL de los dos huecos va, y es la única razón por la que aquí se escucha una media query: no es
 * estado de la página ni un menú que haya que abrir y cerrar, y el contenido existe una sola vez en el DOM (dos puntos
 * de montaje, nunca dos copias).
 */
export function SidePanel({ children }: { children: ReactNode }) {
  const [host, setHost] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const wide = window.matchMedia(WIDE);
    const pick = () => setHost(document.getElementById(wide.matches ? SIDE_PANEL_ID : SIDE_PANEL_MOBILE_ID));
    pick();
    wide.addEventListener("change", pick);
    return () => wide.removeEventListener("change", pick);
  }, []);
  if (!host) return null;
  return createPortal(children, host);
}
