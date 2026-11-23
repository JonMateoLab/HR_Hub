"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { EvolutionChart } from "@/components/charts/EvolutionChart";
import { rowColumns } from "@/components/tables/rowColumns";
import { CategoryBar } from "@/components/ui/CategoryBar";
import { EmptyState } from "@/components/ui/Controls";
import { DataTable } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { ErrorState } from "@/components/ui/ErrorState";
import { KpiHero, KpiTile, Line } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useCut } from "@/lib/cut";
import { fte, kusd, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { Period, ReportView, Row } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const isTotal = (r: Row) => r.label.startsWith("Total ");

/** The home page: the executive summary of the monthly e-mail, for all Iberia or for one country / Org Unit L3. */
export function ReportPage() {
  const cut = useCut();
  const search = useSearchParams();
  const pathname = usePathname();
  const country = search.get("country");
  const l3 = search.get("l3");
  const state = useApi<ReportView>("/api/cargable/report", { ...cut.query, country, l3 });

  // keep the last good answer on screen while a new one loads, so the filters never disappear under the user's hand
  const [kept, setKept] = useState<ReportView | null>(null);
  useEffect(() => {
    if (state.data) setKept(state.data);
  }, [state.data]);
  const data = state.data ?? kept;
  const busy = state.loading && data !== null;

  /** URL of this page with one filter changed (and the period and cut kept). */
  const withFilter = (key: "country" | "l3", value: string | null) => {
    const p = new URLSearchParams(search.toString());
    if (value) p.set(key, value);
    else p.delete(key);
    return `${pathname}?${p.toString()}`;
  };
  const clearHref = (() => {
    const p = new URLSearchParams(search.toString());
    p.delete("country");
    p.delete("l3");
    return `${pathname}?${p.toString()}`;
  })();

  if (state.error && state.error.status !== 404) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (data === null && !state.error) return <PageSkeleton />;

  const noData = state.error?.status === 404;
  const options = data?.filters.options ?? { countries: [], l3: [] };
  const period = cut.period;

  return (
    <div aria-busy={busy} className={busy ? "opacity-70 transition-opacity" : "transition-opacity"}>
      <PageHeader
        title="Resumen de Iberia"
        subtitle={
          data
            ? `Corte del ${longDate(data.as_of)} · ${PERIOD_LABEL[period]} · ${noData ? "sin datos" : data.label}. Chargeability recalculada desde las horas; la variación frente al objetivo sigue la convención del informe oficial.`
            : undefined
        }
      />

      <FilterBar
        countries={options.countries}
        services={options.l3}
        country={country}
        l3={l3}
        onChange={(key, v) => cut.update({ [key]: v })}
        onClear={() => cut.update({ country: null, l3: null })}
        clearHref={clearHref}
      />

      {noData || !data ? (
        <EmptyState
          title="Sin datos para esta combinación de filtros"
          hint="Ese país no tiene personas en ese servicio en el corte elegido. Cambia uno de los filtros o quítalos."
        />
      ) : (
        <>
          <Headline data={data} period={period} />

          <Section title={`Tiempo no cargable (${period}) · ${data.label}`}>
            <div className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
              <CategoryBar categories={data.headline[period].categories} scaleMax={0.2} />
            </div>
          </Section>

          <Section title="Conclusiones">
            <ul className="space-y-3" data-testid="report-summary">
              {data.summary.map((s) => (
                <li key={s.kind} className="rounded-2xl border border-hairline bg-surface px-5 py-4 shadow-card">
                  <p className="eyebrow">{s.title}</p>
                  <p className="mt-1 max-w-[80ch] text-body text-ink">{s.text}</p>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-caption text-muted">
              Resumen automático: solo repite las cifras de las tablas. Las filas de menos de 10 FTE no se destacan.
            </p>
          </Section>

          <Section title={`${data.main.title} · ${PERIOD_LABEL[period]}`}>
            {l3 ? <p className="mb-3 text-body text-muted">Org Unit L4 dentro de {l3}. «(directos)» son las personas asignadas al propio servicio.</p> : null}
            <DataTable
              caption={data.main.title}
              rows={data.main.rows}
              total={data.main.total}
              rowKey={(r) => r.label}
              initialSort={{ key: "fte", dir: "desc" }}
              columns={rowColumns({
                firstHeader: data.main.kind === "l4" ? "Org Unit L4" : "Servicio (Org Unit L3)",
                period,
                first: (r) =>
                  isTotal(r) || data.main.kind === "l4" ? (
                    <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>
                  ) : (
                    <FilterLink href={withFilter("l3", r.label)} title={`Filtrar por ${r.label}`}>
                      {r.label}
                    </FilterLink>
                  ),
              })}
            />
          </Section>

          <Section title={`${data.levels.title} · ${PERIOD_LABEL[period]}`}>
            <DataTable
              caption="Nivel de gestión"
              rows={data.levels.rows}
              total={data.levels.total}
              rowKey={(r) => r.label}
              initialSort={{ key: "fte", dir: "desc" }}
              columns={rowColumns({
                firstHeader: "Nivel",
                period,
                first: (r) => <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>,
              })}
            />
          </Section>

          <Section title={`${data.countries.title} · ${PERIOD_LABEL[period]}`}>
            {country ? <p className="mb-3 text-body text-muted">Todos los países de la selección; filtrado por {country}.</p> : null}
            <DataTable
              caption="País"
              rows={data.countries.rows}
              total={data.countries.total}
              rowKey={(r) => r.label}
              initialSort={{ key: "fte", dir: "desc" }}
              columns={rowColumns({
                firstHeader: "País",
                period,
                first: (r) =>
                  isTotal(r) || r.label.startsWith("(") ? (
                    <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>
                  ) : (
                    <FilterLink href={withFilter("country", r.label)} title={`Filtrar por ${r.label}`}>
                      {r.label}
                    </FilterLink>
                  ),
              })}
            />
          </Section>

          <Section title="Tendencia por corte">
            <EvolutionChart
              title={`Chargeability ${period} de ${data.label} por corte, frente al objetivo`}
              data={data.trend.points.map((p) => ({ as_of: p.as_of, chg: p.chg, goal: p.goal }))}
              series={[
                { key: "chg", label: `Chargeability ${period} · ${data.label}` },
                { key: "goal", label: "Objetivo", dashed: true, color: "#66666F" },
              ]}
            />
            {data.trend.points.some((p) => p.goal_source === "dynamic") ? (
              <p className="mt-2 text-caption text-muted">El objetivo de esta selección es el dinámico, una estimación (~): no existe objetivo oficial para este corte de datos.</p>
            ) : null}
          </Section>
        </>
      )}
    </div>
  );
}

function FilterLink({ href, title, children }: { href: string; title: string; children: ReactNode }) {
  return (
    <Link href={href} title={title} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
      {children}
    </Link>
  );
}

function FilterBar({
  countries,
  services,
  country,
  l3,
  onChange,
  onClear,
  clearHref,
}: {
  countries: string[];
  services: string[];
  country: string | null;
  l3: string | null;
  onChange: (key: "country" | "l3", value: string | null) => void;
  onClear: () => void;
  clearHref: string;
}) {
  return (
    <div role="group" aria-label="Filtros" className="mb-6 flex flex-wrap items-end gap-4 rounded-2xl border border-hairline bg-surface px-5 py-4 shadow-card">
      <Select label="País" allLabel="Todos los países" value={country} options={countries} onChange={(v) => onChange("country", v)} />
      <Select label="Org Unit L3" allLabel="Todos los servicios" value={l3} options={services} onChange={(v) => onChange("l3", v)} />
      {country || l3 ? (
        <a
          href={clearHref}
          onClick={(e) => {
            e.preventDefault();
            onClear();
          }}
          className="inline-flex h-9 items-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken"
        >
          Quitar filtros
        </a>
      ) : null}
    </div>
  );
}

function Select({ label, allLabel, value, options, onChange }: { label: string; allLabel: string; value: string | null; options: string[]; onChange: (v: string | null) => void }) {
  const known = value === null || options.includes(value);
  return (
    <label className="flex flex-col gap-1 text-caption text-muted">
      {label}
      <select
        aria-label={label}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        className="h-9 min-w-48 rounded-md border border-border bg-surface px-2 text-body text-ink"
      >
        <option value="">{allLabel}</option>
        {known ? null : <option value={value ?? ""}>{value}</option>}
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  );
}

function Headline({ data, period }: { data: ReportView; period: Period }) {
  const ptd = data.headline.PTD;
  const qtd = data.headline.QTD;
  const head = data.headline[period];
  const split = data.filters.country ? null : data.countries.rows.filter((r) => (r.fte_share ?? 0) >= 0.0005 && !r.label.startsWith("("));
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <HeroFor row={ptd} period="PTD" active={period === "PTD"} />
      <HeroFor row={qtd} period="QTD" active={period === "QTD"} />
      <KpiTile
        label="FTE"
        value={fte(head.fte).text}
        sub={split && split.length > 1 ? split.map((r) => `${r.label} ${pct(r.fte_share).text}`).join(" · ") : "plantilla del corte"}
      />
      <KpiTile
        label="Variación monetizada PTD"
        value={kusd(ptd.mon_var_kusd).text}
        tone={ptd.mon_var_kusd !== null && ptd.mon_var_kusd < 0 ? "negative" : "positive"}
        sub={<>QTD acumulado: {kusd(qtd.mon_var_kusd).text}</>}
      />
    </div>
  );
}

function HeroFor({ row, period, active }: { row: Row; period: Period; active: boolean }) {
  return (
    <div className={active ? "rounded-2xl ring-2 ring-accent/40" : undefined}>
      <KpiHero label={`Chargeability ${period}`} value={pct(row.chg).text} aside={<GoalBadge source={row.goal_source} />}>
        <Line label="Objetivo">{pct(row.goal).text}</Line>
        <Line label="vs objetivo">
          <Delta value={row.var_pp} />
        </Line>
        <Line label={period === "PTD" ? "vs periodo anterior" : "vs cierre del trimestre anterior"}>
          <Delta value={row.var_prev_pp} estimate={row.prev_is_estimate} />
        </Line>
      </KpiHero>
    </div>
  );
}
