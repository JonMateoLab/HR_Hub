import type { ReactNode } from "react";
import type { Column } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { fte, pct, pp } from "@/lib/format";
import type { Period, Row } from "@/lib/types";

/** The figures every view shows for a row: same columns, same meaning, wherever a row comes from. */
export function rowColumns(opts: { firstHeader: string; first: (r: Row) => ReactNode; period: Period }): Column<Row>[] {
  const prevHeader = opts.period === "PTD" ? "vs previous" : "vs prev. quarter";
  return [
    { key: "name", header: opts.firstHeader, label: opts.firstHeader, render: opts.first, sort: (r) => r.label },
    { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.fte).text, sort: (r) => r.fte },
    { key: "chg", header: "Chargeability", label: "Chargeability", align: "right", render: (r) => pct(r.chg).text, sort: (r) => r.chg },
    {
      key: "goal",
      header: "Target",
      align: "right",
      render: (r) => (
        <span className="inline-flex items-center justify-end gap-2">
          {pct(r.goal).text}
          <GoalBadge source={r.goal_source} />
        </span>
      ),
      sort: (r) => r.goal,
    },
    { key: "var", header: "vs target", label: "Variance against target", align: "right", render: (r) => <Delta value={r.var_pp} />, sort: (r) => r.var_pp_exact },
    {
      key: "prev",
      header: prevHeader,
      label: "Variance against the previous period",
      align: "right",
      render: (r) => <Delta value={r.var_prev_pp} estimate={r.prev_is_estimate} />,
      sort: (r) => r.var_prev_pp_exact,
    },
    {
      // Lo que la fila le cuesta al corte entero. El denominador es fijo, asi que estas SI se suman: las filas dan
      // su cabecera y los servicios dan Iberia (ADR-0057).
      // Va junto a Monetized, no junto a «vs target»: las dos dicen lo que cuesta (en puntos y en dolares), mientras
      // que «vs target» y «vs previous» dicen como va la fila en si. Tres columnas de pp seguidas se confundian.
      key: "impact",
      header: "Impact",
      label: "Impact on the chargeability of the whole cut",
      align: "right",
      render: (r) =>
        r.impact_pp === null ? (
          <span className="text-muted">{pp(null).text}</span>
        ) : (
          <span className={r.impact_pp < 0 ? "text-negative" : r.impact_pp > 0 ? "text-positive" : "text-muted"}>{pp(r.impact_pp, 2).text}</span>
        ),
      sort: (r) => r.impact_pp,
    },
    { key: "mon", header: "Monetized", label: "Monetized variance", align: "right", render: (r) => <Delta value={r.mon_var_kusd} unit="kusd" />, sort: (r) => r.mon_var_kusd },
  ];
}
