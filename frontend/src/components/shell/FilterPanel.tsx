"use client";

import type { ReactNode } from "react";

/** Ask answers each question on its own, so the filters stay on screen (and in the links) but are inactive there. */
export const ASK_NOTE = "Ask answers each question on its own, so these filters do not apply here. They are kept for the other sheets.";

/**
 * El marco de los filtros de la columna izquierda, el mismo en las cinco áreas: el título, los selects que le pasen,
 * el botón de limpiar cuando hay algo puesto y la nota de las hojas que no se cortan por la selección.
 *
 * Estaba copiado cinco veces, con las mismas quince clases en el botón y la frase de Ask escrita cuatro veces: no es
 * código que se rompa, es código que se va separando sin que nadie lo decida.
 */
export function FilterPanel({ children, onClear, note }: { children: ReactNode; onClear?: (() => void) | null; note?: string | null }) {
  return (
    <div role="group" aria-label="Filters" className="grid grid-cols-2 gap-3 lg:grid-cols-1">
      <p className="eyebrow col-span-full">Filters</p>
      {children}
      {onClear ? (
        <button
          type="button"
          onClick={onClear}
          className="col-span-full inline-flex h-9 items-center justify-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken"
        >
          Clear filters
        </button>
      ) : null}
      {note ? (
        <p role="note" className="col-span-full text-caption text-muted">
          {note}
        </p>
      ) : null}
    </div>
  );
}
