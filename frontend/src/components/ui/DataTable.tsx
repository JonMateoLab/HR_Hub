"use client";

import { useMemo, useState, type ReactNode } from "react";
import { ScrollX } from "./ScrollX";

export interface Column<T> {
  key: string;
  header: ReactNode;
  align?: "left" | "right";
  render: (row: T) => ReactNode;
  /** Makes the column sortable: the value rows are ordered by (null always last). */
  sort?: (row: T) => number | string | null;
  /** Plain-text name of the column for assistive tech when `header` is not text. */
  label?: string;
}

interface Props<T> {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  /** Repeated at the bottom as the pinned total of the table. */
  total?: T | null;
  initialSort?: { key: string; dir: "asc" | "desc" };
  emptyText?: string;
  /** Tailwind min-width class for tables whose text columns would otherwise be squeezed on a phone (it scrolls instead). */
  minWidth?: string;
}

/**
 * A plain accessible table: real <table>, sortable headers with aria-sort, first column sticky when it scrolls sideways.
 * Rows are anything: the page decides what each cell shows, the table decides nothing about the domain.
 */
export function DataTable<T>({ caption, columns, rows, rowKey, total, initialSort, emptyText = "Sin filas.", minWidth = "" }: Props<T>) {
  const [sort, setSort] = useState(initialSort ?? null);
  const sorted = useMemo(() => {
    const col = columns.find((c) => c.key === sort?.key);
    if (!col?.sort || !sort) return rows;
    const get = col.sort;
    const dir = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const x = get(a);
      const y = get(b);
      if (x === null && y === null) return 0;
      if (x === null) return 1;
      if (y === null) return -1;
      return (typeof x === "string" && typeof y === "string" ? x.localeCompare(y, "es") : (x as number) - (y as number)) * dir;
    });
  }, [rows, columns, sort]);

  const toggle = (key: string) =>
    setSort((prev) => (prev?.key === key ? { key, dir: prev.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" }));

  if (rows.length === 0 && !total) {
    return <p className="rounded-2xl border border-dashed border-border bg-surface px-6 py-5 text-body text-muted">{emptyText}</p>;
  }

  const th = "border-b border-hairline bg-sunken px-3 py-2 text-caption font-semibold text-muted";
  return (
    <ScrollX className="rounded-2xl border border-hairline bg-surface shadow-card">
      <table className={`w-full border-collapse text-body ${minWidth}`}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c, i) => {
              const active = sort?.key === c.key;
              return (
                <th
                  key={c.key}
                  scope="col"
                  aria-sort={active ? (sort?.dir === "asc" ? "ascending" : "descending") : c.sort ? "none" : undefined}
                  className={`${th} ${i === 0 ? "sticky left-0 z-10 text-left" : ""} ${c.align === "right" ? "whitespace-nowrap text-right" : "text-left"}`}
                >
                  {c.sort ? (
                    <button
                      type="button"
                      onClick={() => toggle(c.key)}
                      aria-label={`Ordenar por ${c.label ?? (typeof c.header === "string" ? c.header : c.key)}`}
                      className={`inline-flex items-center gap-1 ${c.align === "right" ? "flex-row-reverse" : ""} hover:text-ink`}
                    >
                      {c.header}
                      <span aria-hidden="true" className={active ? "text-ink" : "text-faint"}>
                        {active ? (sort?.dir === "asc" ? "▲" : "▼") : "↕"}
                      </span>
                    </button>
                  ) : (
                    c.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={rowKey(r)} className="hover:bg-canvas">
              {columns.map((c, i) => (
                <td
                  key={c.key}
                  className={`border-b border-hairline px-3 py-2 ${i === 0 ? "sticky left-0 z-10 bg-surface text-left" : ""} ${c.align === "right" ? "num whitespace-nowrap text-right" : "text-left"}`}
                >
                  {c.render(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {total ? (
          <tfoot>
            <tr data-testid="table-total" className="bg-sunken font-semibold">
              {columns.map((c, i) => (
                <td
                  key={c.key}
                  className={`border-t-2 border-ink/20 px-3 py-2 ${i === 0 ? "sticky left-0 z-10 bg-sunken text-left" : ""} ${c.align === "right" ? "num whitespace-nowrap text-right" : "text-left"}`}
                >
                  {c.render(total)}
                </td>
              ))}
            </tr>
          </tfoot>
        ) : null}
      </table>
    </ScrollX>
  );
}
