"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { EvolutionChart } from "@/components/charts/EvolutionChart";
import { LevelProfile } from "@/components/charts/LevelProfile";
import { rowColumns } from "@/components/tables/rowColumns";
import { CategoryBar } from "@/components/ui/CategoryBar";
import { EmptyState } from "@/components/ui/Controls";
import { DataTable } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { ErrorState } from "@/components/ui/ErrorState";
import { KpiHero, KpiTile, Line } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { SidePanel } from "@/components/ui/SidePanel";
import { CLAVES_DETALLE, PerimetroChips, PerimetroFiltros } from "@/components/shell/Perimetro";
import { PERIMETER_KEYS, useCut } from "@/lib/cut";
import { fte, kusd, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { Period, ReportView, Row } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const isTotal = (r: Row) => r.label.startsWith("Total ");

/**
 * La portada del área: el resumen ejecutivo del correo mensual, sobre el PERÍMETRO COMPARTIDO (ADR-0050).
 *
 * Antes esta pantalla tenía sus propios filtros —país y Org Unit L3— y su propia forma de escribirlos, así que venir
 * de Foco significaba volver a Iberia entera. Ahora lee el mismo perímetro que las demás y lo manda tal cual.
 */
export function ReportPage() {
  const cut = useCut();
  const search = useSearchParams();
  const perimetro = Object.fromEntries(PERIMETER_KEYS.map((k) => [k, search.get(k)]));
  const state = useApi<ReportView>("/api/cargable/report", { ...cut.query, ...perimetro });

  // keep the last good answer on screen while a new one loads, so the filters never disappear under the user's hand
  const [kept, setKept] = useState<ReportView | null>(null);
  useEffect(() => {
    if (state.data) setKept(state.data);
  }, [state.data]);
  const data = state.data ?? kept;
  const busy = state.loading && data !== null;

  if (state.error && state.error.status !== 404) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (data === null && !state.error) return <PageSkeleton />;

  const noData = state.error?.status === 404;
  const chips = data?.filters.chips ?? [];
  const path = data?.filters.path ?? "";
  // Un recorte por país, nivel o cualquier detalle hace que el enlace a «dónde están esas horas» mienta sobre el
  // perímetro (esa pantalla solo entiende el nodo del árbol), así que con un detalle puesto no se ofrece.
  const soloNodo = CLAVES_DETALLE.every((k) => !search.get(k));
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

      {/* El perímetro vive en el lateral y es el MISMO que el de Foco: las mismas piezas, los mismos nombres y el
          mismo sitio, para que cambiar de sección no sea cambiar de perímetro. */}
      <SidePanel>
        <div className="space-y-5 border-t border-hairline pt-4">
          <section aria-label="Filtros activos">
            <p className="eyebrow mb-2">Estás mirando</p>
            <PerimetroChips chips={chips} ruta="/" />
            {chips.length > 0 ? (
              <p className="mt-2">
                <Link href={cut.href("/", Object.fromEntries(PERIMETER_KEYS.map((k) => [k, null])))} className="text-caption text-muted underline decoration-hairline underline-offset-4 hover:text-ink">
                  Volver al total
                </Link>
              </p>
            ) : null}
          </section>
          <section aria-label="Filtros" className="border-t border-hairline pt-4">
            <p className="eyebrow mb-2">Filtrar por</p>
            <PerimetroFiltros options={data?.filters.options ?? {}} />
          </section>
        </div>
      </SidePanel>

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
              {/* El split de horas sigue un nodo del árbol, no un país: con filtro de país el enlace mentiría sobre el
                  perímetro, así que no se ofrece. */}
              <CategoryBar
                categories={data.headline[period].categories}
                scaleMax={0.2}
                hrefFor={soloNodo ? (key) => cut.href("/horas", { cat: key }) : undefined}
              />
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
            {path ? <p className="mb-3 text-body text-muted">Lo que cuelga de {path}. «(directos)» son las personas asignadas al propio nodo, y por eso no heredan su objetivo oficial.</p> : null}
            <DataTable
              caption={data.main.title}
              rows={data.main.rows}
              total={data.main.total}
              rowKey={(r) => r.label}
              initialSort={{ key: "fte", dir: "desc" }}
              columns={rowColumns({
                firstHeader: path ? "Unidad" : "Servicio (Org Unit L3)",
                period,
                // Cada fila lleva su ruta en el árbol, así que entrar en ella es poner el perímetro ahí: el mismo
                // gesto que en Foco y el mismo enlace. Los «(directos)» no son un nodo, así que no se enlazan.
                first: (r) =>
                  isTotal(r) || !r.path ? (
                    <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>
                  ) : (
                    <FilterLink href={cut.href("/", { path: r.path })} title={`Entrar en ${r.label}`}>
                      {r.label}
                    </FilterLink>
                  ),
              })}
            />
          </Section>

          <Section title={`${data.levels.title} · ${PERIOD_LABEL[period]}`}>
            <LevelProfile rows={data.levels.rows} />
            <DataTable
              caption="Management Level Group"
              rows={data.levels.rows}
              total={data.levels.total}
              rowKey={(r) => r.label}
              columns={rowColumns({
                firstHeader: "Management Level Group",
                period,
                first: (r) => <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>,
              })}
            />
          </Section>

          <Section title={`${data.countries.title} · ${PERIOD_LABEL[period]}`}>
            {data.countries.ignores ? <p className="mb-3 text-body text-muted">Todos los países del perímetro: esta tabla es donde se elige país, así que no aplica ese filtro.</p> : null}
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
                    <FilterLink href={cut.href("/", { country: r.label })} title={`Filtrar por ${r.label}`}>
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

function Headline({ data, period }: { data: ReportView; period: Period }) {
  const ptd = data.headline.PTD;
  const qtd = data.headline.QTD;
  const head = data.headline[period];
  const split = data.filters.details.country ? null : data.countries.rows.filter((r) => (r.fte_share ?? 0) >= 0.0005 && !r.label.startsWith("("));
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
