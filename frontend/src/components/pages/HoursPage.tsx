"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { EvolutionChart } from "@/components/charts/EvolutionChart";
import { HoursConcentration } from "@/components/charts/HoursConcentration";
import { Async } from "@/components/ui/Async";
import { Delta } from "@/components/ui/Delta";
import { PageHeader } from "@/components/ui/PageHeader";
import { PerimetroNoAplica } from "@/components/shell/Perimetro";
import { SidePanel } from "@/components/ui/SidePanel";
import { useCut } from "@/lib/cut";
import { fte, hours, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { HoursRow, HoursSplit } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** Las categorías tal y como se clican en «a dónde van las horas». El orden es el mismo que el de la barra. */
const CATEGORIES = ["BD", "MD&I", "M&O", "S&U", "PD&R", "Ausencia"] as const;

/**
 * El paso siguiente a «a dónde van las horas»: se clica una categoría y esta pantalla dice **dónde están esas horas**
 * —por unidad, escalafón, país, job family e industria, todas a la vez— y **qué vienen haciendo** en los cortes.
 *
 * Hasta dónde llega: el extracto no trae cliente, proyecto ni persona (11 identificadores, spec §2.1), así que la
 * industria es la última parada. La pantalla lo dice en vez de dejar buscando un detalle que no existe.
 */
export function HoursPage() {
  const cut = useCut();
  const search = useSearchParams();
  const raw = search.get("cat") ?? "S&U";
  const cat = (CATEGORIES as readonly string[]).includes(raw) ? raw : "S&U";
  const path = search.get("path") ?? "";

  const state = useApi<HoursSplit>("/api/cargable/hours", { ...cut.query, cat, path: path || null });
  const hrefFor = (changes: { cat?: string; path?: string | null }) =>
    cut.href("/horas", { cat: changes.cat ?? cat, path: changes.path === undefined ? path || null : changes.path });

  return (
    <Async state={state}>
      {(v) => {
        const parts = v.path ? v.path.split(" > ") : [];
        return (
          <>
            <SidePanel>
              <div className="space-y-5 border-t border-hairline pt-4">
                <section aria-label="Categoría">
                  <p className="eyebrow mb-2">Categoría</p>
                  <div className="flex flex-wrap gap-1.5">
                    {CATEGORIES.map((c) => (
                      <Link
                        key={c}
                        href={hrefFor({ cat: c })}
                        aria-current={c === cat ? "page" : undefined}
                        className="pill pill-choice"
                      >
                        {c}
                      </Link>
                    ))}
                  </div>
                </section>

                <section aria-label="Perímetro" className="border-t border-hairline pt-4">
                  <p className="eyebrow mb-2">Perímetro</p>
                  <nav aria-label="Ruta en la organización" className="flex flex-wrap items-center gap-x-1.5 text-caption">
                    {[{ label: "Total Iberia", p: "" }, ...parts.map((x, i) => ({ label: x, p: parts.slice(0, i + 1).join(" > ") }))].map(
                      (c, i, all) =>
                        i === all.length - 1 ? (
                          <span key={c.p || "root"} aria-current="page" className="font-semibold text-ink">
                            {c.label}
                          </span>
                        ) : (
                          <span key={c.p || "root"} className="flex items-center gap-1.5">
                            <Link href={hrefFor({ path: c.p || null })} className="text-muted underline decoration-hairline underline-offset-4 hover:text-ink">
                              {c.label}
                            </Link>
                            <span aria-hidden="true" className="text-faint">›</span>
                          </span>
                        ),
                    )}
                  </nav>
                  <dl className="mt-3 space-y-3">
                    <div>
                      <dt className="eyebrow">Horas</dt>
                      <dd className="num mt-0.5 text-title font-semibold leading-tight text-ink">{hours(v.node.hours).text}</dd>
                      <dd className="text-caption text-muted">
                        {pct(v.node.pct).text} de las horas disponibles
                        {v.category.outside_base ? " (fuera de la base)" : ""}
                      </dd>
                    </div>
                    {v.node.bench_fte !== null ? (
                      <div>
                        <dt className="eyebrow">Equivale a</dt>
                        <dd className="num mt-0.5 text-title font-semibold leading-tight text-ink">{fte(v.node.bench_fte).text} FTE</dd>
                        <dd className="text-caption text-muted">capacidad sin asignar del periodo</dd>
                      </div>
                    ) : null}
                    <div>
                      <dt className="eyebrow">Chargeability del perímetro</dt>
                      <dd className="num mt-0.5 text-body font-semibold text-ink">
                        {pct(v.node.chg).text} <span className="font-normal text-muted">· <Delta value={v.node.var_pp} /></span>
                      </dd>
                    </div>
                  </dl>
                  <p className="mt-3">
                    <Link
                      href={cut.href("/foco", { path: v.path || null })}
                      className="text-caption font-medium text-accent underline decoration-hairline underline-offset-4 hover:decoration-current"
                    >
                      Ver este perímetro en Foco
                    </Link>
                  </p>
                </section>
              </div>
            </SidePanel>

            <PageHeader
              title={v.category.label}
              subtitle={`Dónde están esas horas en ${v.scope_label} · ${PERIOD_LABEL[cut.period]} · corte del ${longDate(v.as_of)}. ${
                v.category.outside_base
                  ? "La ausencia está FUERA de la base de horas disponibles: no es un trozo del 100 % como las demás categorías."
                  : "Dos cifras por fila: dónde está el volumen y cuánto pesa dentro de cada uno. No son la misma pregunta."
              }`}
            />
            <PerimetroNoAplica que="esta pantalla parte las horas de un nodo del árbol, no de un recorte por nivel o país." />

            {v.cuts.length > 1 ? (
              <section aria-label="Evolución de estas horas" className="mb-6">
                <h2 className="eyebrow mb-2">Qué vienen haciendo</h2>
                <EvolutionChart
                  title={`${v.category.label} de ${v.scope_label}, en porcentaje de las horas disponibles, por corte`}
                  height={240}
                  data={v.cuts.map((c) => ({ as_of: c.as_of, pct: c.pct }))}
                  series={[{ key: "pct", label: `${v.category.key} · ${v.scope_label}` }]}
                />
                <Trend first={v.cuts[0]} last={v.cuts[v.cuts.length - 1]} />
              </section>
            ) : null}

            {v.by.map((block) => (
              <section key={block.key} aria-label={block.label} className="mb-6 rounded-2xl border border-hairline bg-surface p-5 shadow-card">
                <h2 className="eyebrow mb-3">{block.label}</h2>
                <HoursConcentration
                  rows={block.rows}
                  label={block.label}
                  linkFor={(r) => <RowLink row={r} blockKey={block.key} hrefFor={hrefFor} />}
                  note={
                    block.key === "industry" ? (
                      <>
                        La industria es la <strong className="text-ink">última parada</strong>: el extracto trae 11 identificadores
                        (unidad L3 a L7, Management Level Group, país, Management Level, Job Family e Industria) y{" "}
                        <strong className="text-ink">ninguno es el cliente</strong>, ni el proyecto ni la persona. Para bajar a cliente
                        haría falta un extracto que lo traiga por hoja, con estas mismas horas.
                      </>
                    ) : undefined
                  }
                />
              </section>
            ))}
          </>
        );
      }}
    </Async>
  );
}

/** De dónde a dónde ha ido esta categoría en los cortes que hay. */
function Trend({ first, last }: { first?: HoursSplit["cuts"][number]; last?: HoursSplit["cuts"][number] }) {
  if (!first || !last) return null;
  return (
    <p className="mt-2 max-w-[85ch] text-caption text-muted">
      Del {longDate(first.as_of)} al {longDate(last.as_of)}: <strong className="num text-ink">{pct(first.pct).text}</strong> →{" "}
      <strong className="num text-ink">{pct(last.pct).text}</strong> de las horas disponibles ({hours(first.hours).text} →{" "}
      {hours(last.hours).text}). Cada punto es un corte publicado; si el nodo no existía en un corte, ese corte no aparece.
    </p>
  );
}

/** Una unidad baja al mismo split de su subárbol; un valor de otra dimensión se abre en Foco, con su detalle completo. */
function RowLink({
  row,
  blockKey,
  hrefFor,
}: {
  row: HoursRow;
  blockKey: string;
  hrefFor: (changes: { cat?: string; path?: string | null }) => string;
}) {
  const cut = useCut();
  if (row.direct) return <span className="italic text-muted">{row.label}</span>;
  if (blockKey === "org" && row.path) {
    return (
      <Link href={hrefFor({ path: row.path })} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
        {row.label}
      </Link>
    );
  }
  if (row.filter_key && row.filter_value && !row.label.startsWith("(")) {
    return (
      <Link
        href={cut.href("/foco", { [row.filter_key]: row.filter_value, by: "org" })}
        title={`Ver ${row.label} en Foco, con su chargeability y su desglose`}
        className="underline decoration-hairline underline-offset-4 hover:decoration-ink"
      >
        {row.label}
      </Link>
    );
  }
  return <span>{row.label}</span>;
}
