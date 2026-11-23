"use client";

import { useMemo, useState } from "react";
import { EvolutionChart, SERIES_COLORS } from "@/components/charts/EvolutionChart";
import { Async } from "@/components/ui/Async";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Delta } from "@/components/ui/Delta";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { useCut } from "@/lib/cut";
import { fte, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { EvolutionPoint, EvolutionView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

interface ServiceRow {
  service: string;
  last: EvolutionPoint;
}

export function EvolutionPage() {
  const cut = useCut();
  const evolution = useApi<EvolutionView>("/api/cargable/evolution", { period: cut.period });
  return (
    <>
      <PageHeader
        title="Evolución"
        subtitle={`${PERIOD_LABEL[cut.period]} en cada corte quincenal. El PTD compara el periodo en curso; el QTD acumula el trimestre.`}
      />
      <Async state={evolution}>{(ev) => <Content ev={ev} period={cut.period} />}</Async>
    </>
  );
}

function Content({ ev, period }: { ev: EvolutionView; period: "PTD" | "QTD" }) {
  const last = ev.points[ev.points.length - 1];
  // Default selection: the five biggest services of the latest cut; the user can add or remove any.
  const bySize = useMemo(
    () => Object.entries(ev.services).map(([name, pts]) => ({ name, fte: pts[pts.length - 1]?.fte ?? 0 })).sort((a, b) => b.fte - a.fte),
    [ev.services],
  );
  const [selected, setSelected] = useState<string[]>(() => bySize.filter((s) => s.fte > 0).slice(0, 5).map((s) => s.name));

  const chartData = useMemo(
    () =>
      ev.cuts.map((as_of, i) => {
        const row: Record<string, number | string | null> = { as_of };
        for (const name of selected) row[name] = ev.services[name]?.[i]?.chg ?? null;
        return row;
      }),
    [ev, selected],
  );

  const rows: ServiceRow[] = Object.entries(ev.services)
    .map(([service, pts]) => ({ service, last: pts[pts.length - 1] }))
    .filter((r): r is ServiceRow => r.last !== undefined && (r.last.fte ?? 0) > 0);

  const columns: Column<ServiceRow>[] = [
    { key: "service", header: "Servicio", label: "Servicio", render: (r) => r.service, sort: (r) => r.service },
    { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.last.fte).text, sort: (r) => r.last.fte },
    { key: "chg", header: "Chargeability", align: "right", render: (r) => pct(r.last.chg).text, sort: (r) => r.last.chg },
    {
      key: "prev",
      header: "vs corte anterior",
      label: "Variación frente al corte anterior",
      align: "right",
      render: (r) => <Delta value={r.last.var_vs_prev_cut_pp} />,
      sort: (r) => r.last.var_vs_prev_cut_pp,
    },
    { key: "mon", header: "Monetizada", align: "right", render: (r) => <Delta value={r.last.mon_var_kusd} unit="kusd" />, sort: (r) => r.last.mon_var_kusd },
  ];

  return (
    <>
      <EvolutionChart
        title={`Chargeability ${period} de Iberia por corte, frente al objetivo`}
        data={ev.points.map((p) => ({ as_of: p.as_of, chg: p.chg, goal: p.goal }))}
        series={[
          { key: "chg", label: "Iberia" },
          { key: "goal", label: "Objetivo", dashed: true, color: "#66666F" },
        ]}
      />
      <p className="mt-2 text-caption text-muted">
        {ev.cuts.length} cortes, del {longDate(ev.cuts[0])} al {longDate(ev.cuts[ev.cuts.length - 1])}.
        {last?.var_vs_prev_cut_pp != null ? <> Último movimiento de Iberia: <Delta value={last.var_vs_prev_cut_pp} /> frente al corte anterior.</> : null}
      </p>

      <Section title="Servicios">
        <fieldset className="mb-4">
          <legend className="mb-2 text-caption text-muted">Servicios en el gráfico</legend>
          <div className="flex flex-wrap gap-2">
            {bySize
              .filter((s) => s.fte > 0)
              .map((s) => {
                const on = selected.includes(s.name);
                const idx = selected.indexOf(s.name);
                return (
                  <label
                    key={s.name}
                    className={`inline-flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1 text-body ${on ? "border-ink/40 bg-surface text-ink" : "border-hairline bg-canvas text-muted"}`}
                  >
                    <input
                      type="checkbox"
                      checked={on}
                      onChange={() => setSelected((cur) => (cur.includes(s.name) ? cur.filter((n) => n !== s.name) : [...cur, s.name]))}
                      className="size-3.5 accent-[#5E46B4]"
                    />
                    {on ? <span aria-hidden="true" className="inline-block size-2 rounded-sm" style={{ background: SERIES_COLORS[idx % SERIES_COLORS.length] }} /> : null}
                    {s.name}
                  </label>
                );
              })}
          </div>
        </fieldset>
        {selected.length > 0 ? (
          <EvolutionChart
            title={`Chargeability ${period} por servicio y corte`}
            data={chartData}
            series={selected.map((name) => ({ key: name, label: name }))}
            height={320}
          />
        ) : (
          <p className="rounded-2xl border border-dashed border-border bg-surface px-6 py-5 text-body text-muted">Elige al menos un servicio.</p>
        )}
      </Section>

      <Section title={`Cambio frente al corte anterior · ${longDate(ev.cuts[ev.cuts.length - 1])}`}>
        <DataTable
          caption="Variación de cada servicio frente al corte anterior"
          rows={rows}
          rowKey={(r) => r.service}
          initialSort={{ key: "prev", dir: "asc" }}
          columns={columns}
        />
      </Section>
    </>
  );
}
