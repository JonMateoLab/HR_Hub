import type { ReactNode } from "react";
import { fte as fteFmt, hours as hoursFmt, isNum, pct } from "@/lib/format";
import type { HoursRow } from "@/lib/types";

/**
 * Dónde se concentran las horas de una categoría, por una dimensión.
 *
 * Dos barras por fila porque son dos preguntas distintas: **dónde está el volumen** (qué parte de las horas del nodo
 * caen aquí) y **cuánto pesa dentro** (esas horas sobre las horas disponibles de la propia fila). Una unidad pequeña
 * puede tener el peso más alto y mover pocas horas; ordenar por una u otra cambia a quién se revisa primero. Las dos
 * escalas son distintas, así que son dos columnas que comparten las filas y nunca dos ejes en el mismo gráfico.
 */
export function HoursConcentration({
  rows,
  label,
  linkFor,
  note,
}: {
  rows: HoursRow[];
  label: string;
  linkFor?: (row: HoursRow) => ReactNode;
  note?: ReactNode;
}) {
  const withHours = rows.filter((r) => r.hours > 0);
  if (withHours.length === 0) {
    return (
      <p className="text-caption text-muted">
        Ninguna fila de {label.toLowerCase()} tiene horas de esta categoría en este corte.
      </p>
    );
  }
  const maxShare = Math.max(...withHours.map((r) => r.share ?? 0));
  const maxPct = Math.max(...withHours.map((r) => r.pct ?? 0));

  return (
    <div>
      <table className="w-full border-collapse text-caption">
        <caption className="sr-only">
          {label}: horas de la categoría, parte del total del nodo y peso sobre sus propias horas disponibles
        </caption>
        <thead>
          <tr className="text-left text-muted">
            <th scope="col" className="pb-2 pr-3 font-medium">
              {label}
            </th>
            <th scope="col" className="pb-2 pr-3 font-medium">
              Dónde está el volumen
            </th>
            <th scope="col" className="pb-2 font-medium">
              Peso sobre sus horas disponibles
            </th>
          </tr>
        </thead>
        <tbody>
          {withHours.map((r) => (
            <tr key={r.label} className="border-t border-hairline/70">
              <th scope="row" className="py-2 pr-3 text-left font-medium text-ink">
                {linkFor ? linkFor(r) : r.label}
                {r.fte ? <span className="num ml-2 font-normal text-muted">{fteFmt(r.fte).text} FTE</span> : null}
              </th>
              <td className="py-2 pr-3">
                <div className="flex items-center gap-2">
                  <div aria-hidden="true" className="h-2.5 w-full min-w-[4rem] rounded-sm bg-sunken">
                    <div
                      className="h-2.5 rounded-sm bg-accent"
                      style={{ width: `${((r.share ?? 0) / (maxShare || 1)) * 100}%` }}
                      title={`${hoursFmt(r.hours).text} · ${pct(r.share).text} de las horas del nodo`}
                    />
                  </div>
                  <span className="num w-28 shrink-0 whitespace-nowrap text-right text-ink">
                    {hoursFmt(r.hours).text} <span className="text-muted">({pct(r.share).text})</span>
                  </span>
                </div>
              </td>
              <td className="py-2">
                <div className="flex items-center gap-2">
                  <div aria-hidden="true" className="h-2.5 w-full min-w-[4rem] rounded-sm bg-sunken">
                    <div
                      className="h-2.5 rounded-sm"
                      style={{ width: `${((r.pct ?? 0) / (maxPct || 1)) * 100}%`, background: "rgb(var(--rgb-series-2))" }}
                      title={`${pct(r.pct).text} de sus horas disponibles`}
                    />
                  </div>
                  <span className={`num w-16 shrink-0 text-right font-medium ${isNum(r.pct) && r.pct >= maxPct ? "text-ink" : "text-muted"}`}>
                    {pct(r.pct).text}
                  </span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {note ? <div className="mt-3 text-caption text-muted">{note}</div> : null}
    </div>
  );
}
