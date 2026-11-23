import type { ReactNode } from "react";
import type { Column } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { fte, pct } from "@/lib/format";
import type { Period, Row } from "@/lib/types";

/** The figures every view shows for a row: same columns, same meaning, wherever a row comes from. */
export function rowColumns(opts: { firstHeader: string; first: (r: Row) => ReactNode; period: Period }): Column<Row>[] {
  const prevHeader = opts.period === "PTD" ? "vs anterior" : "vs trim. anterior";
  return [
    { key: "name", header: opts.firstHeader, label: opts.firstHeader, render: opts.first, sort: (r) => r.label },
    { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.fte).text, sort: (r) => r.fte },
    { key: "chg", header: "Chargeability", label: "Chargeability", align: "right", render: (r) => pct(r.chg).text, sort: (r) => r.chg },
    {
      key: "goal",
      header: "Objetivo",
      align: "right",
      render: (r) => (
        <span className="inline-flex items-center justify-end gap-2">
          {pct(r.goal).text}
          <GoalBadge source={r.goal_source} />
        </span>
      ),
      sort: (r) => r.goal,
    },
    { key: "var", header: "vs objetivo", label: "Variación frente al objetivo", align: "right", render: (r) => <Delta value={r.var_pp} />, sort: (r) => r.var_pp_exact },
    {
      key: "prev",
      header: prevHeader,
      label: "Variación frente al periodo anterior",
      align: "right",
      render: (r) => <Delta value={r.var_prev_pp} estimate={r.prev_is_estimate} />,
      sort: (r) => r.var_prev_pp_exact,
    },
    { key: "mon", header: "Monetizada", label: "Variación monetizada", align: "right", render: (r) => <Delta value={r.mon_var_kusd} unit="kusd" />, sort: (r) => r.mon_var_kusd },
  ];
}
