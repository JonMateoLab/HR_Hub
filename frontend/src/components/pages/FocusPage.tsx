"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api";
import { Async } from "@/components/ui/Async";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { HoursGo } from "@/components/ui/HoursGo";
import { LevelProfile } from "@/components/charts/LevelProfile";
import { PageHeader } from "@/components/ui/PageHeader";
import { SidePanel } from "@/components/ui/SidePanel";
import { CLAVES_DETALLE, PerimetroChips, PerimetroFiltros, type ClaveDetalle } from "@/components/shell/Perimetro";
import { areaPath, useCut } from "@/lib/cut";
import { fte, hours, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { BreakdownKey, Evidence, FocusRow, FocusView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/**
 * Los filtros que esta pantalla acumula son el PERÍMETRO COMPARTIDO (ADR-0050): las claves, las etiquetas y las dos
 * piezas del lateral vienen de `shell/Perimetro`, no se escriben aquí. Todos viven en la URL, así que una vista se
 * puede mandar por correo y el botón de atrás funciona.
 */
const DETAIL_KEYS = CLAVES_DETALLE;
type DetailKey = ClaveDetalle;
type FilterKey = "path" | DetailKey;

/** Desgloses que son un escalafón: su orden lo fija el motor (senioridad) y la tabla no lo cambia. */
const LADDER = new Set<string>(["level", "mgmt_level"]);

/** Una cifra del lateral: la misma que antes estaba en una tarjeta, en una columna estrecha. */
/** Qué significa bajar por cada dimensión, en una frase: se lee al pasar el ratón por la píldora del desglose. */
const BY_HELP: Record<BreakdownKey, string> = {
  org: "Baja un nivel por el árbol de la organización.",
  level: "Los seis grupos del Management Level Group, de Accenture Leadership a Associate.",
  country: "España, Portugal y Andorra.",
  mgmt_level:
    "El career level, que viene en el propio dato (5-Associate Director, 11-Analyst...): de Senior MD arriba al CL más bajo abajo.",
  job_family: "La familia de puesto.",
  industry: "La industria asignada.",
};

/**
 * Guardar una vista hace UNA pregunta, y es la que importa: ¿quieres el resultado de ESTA quincena, congelado, o una
 * pregunta viva que siga al último corte? En pantalla se parecen y significan cosas distintas, así que se elige aquí
 * y no se adivina nunca.
 */
function SaveToPanel({ v, period, asOf }: { v: FocusView; period: string; asOf: string | null }) {
  const [state, setState] = useState<"idle" | "choosing" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  const save = async (cutMode: "pinned" | "latest") => {
    setState("saving");
    setError(null);
    try {
      await apiFetch("/api/cargable/panel", {
        method: "POST",
        body: {
          kind: "focus",
          period,
          cut_mode: cutMode,
          ...(asOf ? { as_of: asOf } : {}),
          definition: {
            by: v.by,
            ...Object.fromEntries(v.filters.filter((c) => c.key !== "path").map((c) => [c.key, c.value])),
            path: v.path || null,
          },
        },
      });
      setState("saved");
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se ha podido guardar.");
      setState("choosing");
    }
  };

  if (state === "saved") {
    return (
      <span className="text-caption text-muted">
        Guardada ·{" "}
        <Link href={areaPath("/mi-panel")} className="font-medium text-accent underline decoration-hairline underline-offset-4">
          Ver Mi panel
        </Link>
      </span>
    );
  }
  if (state === "idle") {
    return (
      <button
        type="button"
        onClick={() => setState("choosing")}
        className="text-caption font-medium text-accent underline decoration-hairline underline-offset-4 hover:decoration-current"
      >
        Guardar en Mi panel
      </button>
    );
  }
  return (
    <span className="flex flex-wrap items-center gap-2 text-caption">
      <span className="text-muted">Guardar como:</span>
      {/* Estos dos EJECUTAN algo, así que llevan forma de botón y no de píldora, aunque estén en la misma fila
          (ADR-0047 §4): redondos se confundían con una opción de un grupo. */}
      <button
        type="button"
        disabled={state === "saving"}
        onClick={() => void save("pinned")}
        title="Congela el corte: la tarjeta enseñará siempre las cifras de esta quincena."
        className="rounded-md border border-border bg-surface px-2.5 py-1 font-medium text-ink hover:bg-sunken disabled:opacity-50"
      >
        Esta quincena{v.as_of ? ` (${longDate(v.as_of)})` : ""}
      </button>
      <button
        type="button"
        disabled={state === "saving"}
        onClick={() => void save("latest")}
        title="La tarjeta se recalcula sobre el corte más reciente cada vez que abras Mi panel."
        className="rounded-md border border-border bg-surface px-2.5 py-1 font-medium text-ink hover:bg-sunken disabled:opacity-50"
      >
        Siempre el último corte
      </button>
      <button type="button" onClick={() => setState("idle")} className="text-muted underline decoration-hairline underline-offset-4 hover:text-ink">
        Cancelar
      </button>
      {error ? <span className="text-negative">{error}</span> : null}
    </span>
  );
}

/**
 * De dónde sale una cifra: corte, filtros, numerador, denominador, fórmula y las filas que se han sumado.
 *
 * Con `row` añade además **a dónde van SUS horas**, comparadas con el reparto de Total Iberia (ADR-0046): sin esa
 * referencia «S&U 6,4 %» no dice nada; con ella se ve si a esa fila le sobra banquillo o formación.
 */
function VerCalculo({
  ev,
  what,
  row,
  reference,
}: {
  ev: Evidence;
  what: string;
  row?: FocusRow;
  reference?: FocusView["reference"];
}) {
  const num = ev.numerator.value;
  const den = ev.denominator.value;
  return (
    <details className="mt-1 text-caption">
      <summary className="cursor-pointer text-muted underline decoration-hairline underline-offset-4 hover:text-ink">
        Ver cálculo
      </summary>
      <div className="mt-2 space-y-2 rounded-xl border border-hairline bg-sunken p-3 text-ink">
        <p className="font-semibold">{what}</p>
        <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr]">
          <dt className="text-muted">Corte</dt>
          <dd className="num">
            {longDate(ev.as_of)} · {ev.period}
          </dd>
          <dt className="text-muted">Filtros aplicados</dt>
          <dd>
            {ev.filters.length === 0 ? "ninguno (Total Iberia)" : ev.filters.map((f) => `${f.label}: ${f.value}`).join(" · ")}
          </dd>
          <dt className="text-muted">Fórmula</dt>
          <dd>{ev.formula}</dd>
          <dt className="text-muted">Numerador</dt>
          <dd className="num">
            {ev.numerator.name} = {hours(num).text}
          </dd>
          <dt className="text-muted">Denominador</dt>
          <dd className="num">
            {ev.denominator.name} = {hours(den).text}
          </dd>
          <dt className="text-muted">Resultado</dt>
          <dd className="num font-semibold">{pct(ev.result, 2).text}</dd>
          <dt className="text-muted">Objetivo</dt>
          <dd>
            <span className="num">{pct(ev.goal.value, 2).text}</span> — {ev.goal.label}
          </dd>
          <dt className="text-muted">Déficit en horas</dt>
          <dd>
            <span className="num font-semibold">{hours(ev.deficit.value).text}</span>
            <span className="block text-muted">{ev.deficit.formula}</span>
          </dd>
          <dt className="text-muted">Filas sumadas</dt>
          <dd className="num">
            {ev.rows.leaves} filas hoja
            {ev.rows.excel_rows ? ` · filas ${ev.rows.excel_rows[0]}–${ev.rows.excel_rows[1]} del Excel` : ""}
          </dd>
          <dt className="text-muted">Fichero</dt>
          <dd className="break-all">
            {ev.rows.source_file}
            {ev.rows.sha256 ? <span className="block text-muted">sha256 {ev.rows.sha256.slice(0, 16)}…</span> : null}
          </dd>
        </dl>
        {row ? (
          <div className="border-t border-hairline pt-2">
            <p className="mb-2 font-semibold">A dónde van sus horas</p>
            <HoursGo
              categories={row.categories}
              prevCategories={row.prev_categories}
              absencePct={row.absence_pct}
              benchFte={row.bench_fte}
              reference={reference?.categories}
              compact
            />
          </div>
        ) : null}
      </div>
    </details>
  );
}

function SideFigure({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div>
      <dt className="eyebrow">{label}</dt>
      <dd className="num mt-0.5 text-title font-semibold leading-tight text-ink">{value}</dd>
      {sub ? <dd className="mt-0.5 text-caption text-muted">{sub}</dd> : null}
    </div>
  );
}

/** The three measures of the gap, side by side. They rank units differently: that is the point of showing them. */
function Rankings({ v }: { v: FocusView }) {
  const entries = v.rankings.order.filter((m) => (v.rankings.top[m] ?? []).length > 0);
  if (entries.length === 0) return null;
  return (
    <section className="mb-6 rounded-2xl border border-hairline bg-surface p-5 shadow-card">
      <h2 className="eyebrow mb-1">Quién va peor, según qué medida</h2>
      <p className="mb-3 max-w-[80ch] text-caption text-muted">
        {v.rankings.agree
          ? "Las tres medidas coinciden en quién va peor."
          : "Las tres medidas NO coinciden. Un gap grande en puntos porcentuales sobre poca gente mueve pocas horas; elegir una medida u otra cambia a quién se revisa primero."}
      </p>
      <div className="grid gap-4 md:grid-cols-3">
        {entries.map((m) => (
          <div key={m}>
            <h3 className="text-caption font-semibold text-ink">{v.rankings.labels[m]}</h3>
            <ol className="mt-1 space-y-0.5 text-caption text-muted">
              {(v.rankings.top[m] ?? []).map((label, i) => (
                <li key={label}>
                  <span className="num text-faint">{i + 1}.</span> {i === 0 ? <strong className="text-ink">{label}</strong> : label}
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </section>
  );
}

export function FocusPage() {
  const cut = useCut();
  const search = useSearchParams();

  const path = search.get("path") ?? "";
  const details: Record<DetailKey, string | null> = {
    level: search.get("level"),
    country: search.get("country"),
    mgmt_level: search.get("mgmt_level"),
    job_family: search.get("job_family"),
    industry: search.get("industry"),
  };
  const by = (search.get("by") ?? "org") as BreakdownKey;

  const state = useApi<FocusView>("/api/cargable/focus", {
    ...cut.query,
    path: path || null,
    by,
    ...details,
  });

  /** A link that KEEPS every active filter and changes only what is passed. */
  const linkTo = (changes: Partial<Record<FilterKey | "by", string | null>>) => {
    const next: Record<string, string | null> = { path: path || null, by, ...details, ...changes };
    return cut.href("/foco", next);
  };

  /** After applying a filter, break down by the first dimension not used yet: never re-offer what is already fixed. */
  const nextBy = (used: BreakdownKey, hasChildren: boolean): BreakdownKey => {
    if (used === "org" && hasChildren) return "org";
    const taken = new Set<string>(Object.entries(details).filter(([, v]) => v).map(([k]) => k));
    if (used !== "org") taken.add(used);
    return (DETAIL_KEYS.find((k) => !taken.has(k)) ?? "level") as BreakdownKey;
  };

  return (
    <Async state={state}>
      {(v) => {
        const active = v.filters;
        const columnsFor = (by: BreakdownKey, byLabel: string): Column<FocusRow>[] => [
          {
            key: "name",
            header: byLabel,
            label: byLabel,
            sort: (r) => r.label,
            render: (r) => {
              if (r.direct) return <span className="italic text-muted">(directos)</span>;
              const target =
                by === "org"
                  ? linkTo({ path: r.path ?? null, by: nextBy("org", Boolean(r.has_children)) })
                  : linkTo({ [by]: r.filter_value ?? r.label, by: nextBy(by, false) });
              return (
                <Link href={target} className="font-medium underline decoration-hairline underline-offset-4 hover:decoration-ink">
                  {r.label}
                </Link>
              );
            },
          },
          { key: "fte", header: "FTE", align: "right", sort: (r) => r.fte, render: (r) => fte(r.fte).text },
          { key: "chg", header: "Chargeability", label: "Chargeability", align: "right", sort: (r) => r.chg, render: (r) => pct(r.chg).text },
          {
            key: "goal",
            header: "Objetivo",
            align: "right",
            sort: (r) => r.goal,
            render: (r) => (
              <span className="inline-flex items-center justify-end gap-2">
                {pct(r.goal).text}
                <GoalBadge source={r.goal_source} />
              </span>
            ),
          },
          { key: "var", header: "vs objetivo", label: "Variación frente al objetivo en puntos porcentuales", align: "right", sort: (r) => r.var_pp_exact, render: (r) => <Delta value={r.var_pp} /> },
          {
            key: "deficit",
            header: "Déficit (horas)",
            label: "Déficit neto en horas frente al objetivo",
            align: "right",
            sort: (r) => r.deficit_hrs,
            render: (r) => (
              <span className={r.deficit_hrs !== null && r.deficit_hrs < 0 ? "font-semibold text-negative" : undefined}>{hours(r.deficit_hrs).text}</span>
            ),
          },
          { key: "mon", header: "Monetizada", label: "Variación monetizada", align: "right", sort: (r) => r.mon_var_kusd, render: (r) => <Delta value={r.mon_var_kusd} unit="kusd" /> },
          {
            key: "evidence",
            header: "Cálculo",
            render: (r) => <VerCalculo ev={r.evidence} what={`${r.label} · ${byLabel}`} row={r} reference={v.reference} />,
          },
        ];
        const columns = columnsFor(v.by, v.by_label);

        return (
          <>
            {/* El lateral: dónde estoy, qué estoy mirando y cuánto. La pantalla queda entera para las cifras. */}
            <SidePanel>
              <div className="space-y-5 border-t border-hairline pt-4">
                <section aria-label="Filtros activos">
                  <p className="eyebrow mb-2">Estás mirando</p>
                  <PerimetroChips chips={active} ruta="/foco" alCambiarUnidad={{ by: "org" }} />
                  <p className="mt-2 text-caption text-muted">
                    <strong className="text-ink">
                      {fte(v.coverage.fte).text} de {fte(v.coverage.fte_total).text} FTE
                    </strong>{" "}
                    de Iberia ({pct(v.coverage.share).text})
                    {v.is_total ? "" : ". No es el total de Iberia."}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
                    <SaveToPanel v={v} period={cut.period} asOf={cut.asOf} />
                    {/* the perimeter travels to Consulta, so a question asked there does not have to repeat the filters */}
                    <Link
                      href={cut.href("/ask", { path: path || null, ...details })}
                      className="text-caption font-medium text-accent underline decoration-hairline underline-offset-4 hover:decoration-current"
                    >
                      Preguntar sobre esto
                    </Link>
                    {active.length > 0 ? (
                      <Link href={cut.href("/foco")} className="text-caption text-muted underline decoration-hairline underline-offset-4 hover:text-ink">
                        Volver al total
                      </Link>
                    ) : null}
                  </div>
                </section>

                {/* Las cuatro cifras del perímetro, en columna. */}
                <dl aria-label="Cifras del perímetro" className="space-y-3 border-t border-hairline pt-4">
                  <SideFigure label="Chargeability" value={pct(v.node.chg).text} sub={<GoalBadge source={v.node.goal_source} />} />
                  <SideFigure label="Objetivo" value={pct(v.node.goal).text} sub={<span>vs objetivo: <Delta value={v.node.var_pp} /></span>} />
                  <SideFigure label="Déficit en horas" value={hours(v.node.deficit_hrs).text} sub="horas que faltan para el objetivo" />
                  <SideFigure label="Monetizada" value={<Delta value={v.node.mon_var_kusd} unit="kusd" />} sub="frente al objetivo dinámico" />
                </dl>

                {/* Filtrar sin salir de aquí: lo que se puede elegir todavía en cada dimensión, con el resto puesto. */}
                <section aria-label="Filtros" className="border-t border-hairline pt-4">
                  <p className="eyebrow mb-2">Filtrar por</p>
                  <PerimetroFiltros options={v.options} alCambiarUnidad={{ by: "org" }} />
                </section>

                {/* Desglose: a qué dimensión bajo ahora. Las ya filtradas no se ofrecen. */}
                <section aria-label="Desglosar por" className="border-t border-hairline pt-4">
                  <p className="eyebrow mb-2">Desglosar por</p>
                  <div className="flex flex-wrap gap-1.5">
                    {v.breakdowns
                      .filter((b) => b.key === "org" || !details[b.key as DetailKey])
                      .map((b) => (
                        <Link
                          key={b.key}
                          href={linkTo({ by: b.key })}
                          aria-current={b.key === v.by ? "page" : undefined}
                          title={BY_HELP[b.key]}
                          className="pill pill-choice"
                        >
                          {b.label}
                        </Link>
                      ))}
                  </div>
                </section>
              </div>
            </SidePanel>

            <PageHeader
              title={v.coverage.scope_label}
              subtitle={`Foco · ${PERIOD_LABEL[cut.period]} · corte del ${longDate(v.as_of)}. Elige una unidad, baja al nivel y al detalle sin perder los filtros, y comprueba de dónde sale cada cifra.`}
            />

            {/* La evidencia del perímetro: de dónde sale la cifra que está arriba, en el lateral. */}
            <div className="mb-6">
              <VerCalculo ev={v.node.evidence} what={v.coverage.scope_label} />
            </div>

            {/* De qué está hecho el déficit. El gap dice cuánto falta; esto dice de qué, que es lo que se puede accionar. */}
            <section aria-label="A dónde van las horas" className="mb-6 rounded-2xl border border-hairline bg-surface p-5 shadow-card">
              <h2 className="eyebrow mb-1">A dónde van las horas</h2>
              <p className="mb-3 max-w-[80ch] text-caption text-muted">
                El tiempo no cargable de este perímetro sobre sus horas disponibles, comparado con {v.reference.label}
                {v.is_total ? "" : " (el perímetro completo)"}. Dos unidades con el mismo gap pueden necesitar decisiones opuestas.
              </p>
              <HoursGo
                categories={v.node.categories}
                prevCategories={v.node.prev_categories}
                absencePct={v.node.absence_pct}
                benchFte={v.node.bench_fte}
                reference={v.is_total ? undefined : v.reference.categories}
                referenceLabel={v.reference.label}
                hrefFor={(key) => cut.href("/horas", { cat: key, path: path || null })}
              />
              <p className="mt-3 max-w-[80ch] text-caption text-muted">
                Clica una categoría para ver <strong className="text-ink">dónde están esas horas</strong>: por unidad,
                escalafón, país, job family e industria, y qué vienen haciendo corte a corte.
              </p>
            </section>

            {/* El escalafón, cuando el desglose es por Management Level Group: tamaño y desvío de un vistazo. */}
            {v.by === "level" ? <LevelProfile rows={v.rows} /> : null}

            <Rankings v={v} />

            {/* Un escalafón se lee en su orden, no de peor a mejor: ahí manda el motor y la tabla no reordena sola. */}
            <DataTable
              caption={`${v.by_label} dentro de ${v.coverage.scope_label}`}
              rows={v.rows}
              rowKey={(r) => r.path ?? `${r.filter_key}:${r.label}`}
              total={v.node}
              initialSort={LADDER.has(v.by) ? undefined : { key: "deficit", dir: "asc" }}
              emptyText="Este perímetro no se puede desglosar más por esta dimensión."
              columns={columns}
              minWidth="min-w-[62rem]"
            />

            {/* A5: el neto dice cómo va el perímetro; el bruto dice a cuánta gente hay que ir a ver. No son lo mismo. */}
            {v.spread.rows_below > 0 && v.spread.rows_above > 0 ? (
              <section aria-label="Déficit bruto y neto" className="mt-4 rounded-2xl border border-hairline bg-surface p-5 shadow-card">
                <h2 className="eyebrow mb-1">Déficit bruto y neto</h2>
                <p className="max-w-[85ch] text-body text-ink">
                  Las {v.spread.rows_below} filas por debajo del objetivo suman{" "}
                  <strong className="num text-negative">{hours(v.spread.deficit_hrs).text}</strong>, y las {v.spread.rows_above} que
                  van por encima aportan <strong className="num text-positive">{hours(v.spread.surplus_hrs).text}</strong>: un neto de{" "}
                  <span className="num font-semibold">{hours(v.spread.net_hrs).text}</span>.
                  {v.spread.offset_share !== null ? (
                    <>
                      {" "}
                      Es decir, la compensación tapa el{" "}
                      <strong className="text-ink">{pct(v.spread.offset_share).text}</strong> del trabajo que hay dentro.
                    </>
                  ) : null}
                </p>
                <p className="mt-2 max-w-[85ch] text-caption text-muted">
                  El neto es la cifra que se publica y la correcta para saber cómo va el perímetro; el bruto es la que dice a cuántos
                  equipos hay que ir a ver. La suma de las filas no tiene por qué coincidir con el déficit del perímetro: cada fila se
                  compara con SU objetivo efectivo, y el oficial solo existe para Iberia y para un servicio sin filtrar.
                  {v.spread.rows_without_goal > 0 ? ` ${v.spread.rows_without_goal} fila(s) sin objetivo quedan fuera de esta cuenta.` : ""}
                </p>
              </section>
            ) : null}

            {/* La ficha de una unidad: las subunidades solas no dicen dónde está el problema. */}
            {v.secondary ? (
              <section aria-label={`${v.secondary.by_label} dentro de ${v.coverage.scope_label}`} className="mt-8">
                <h2 className="eyebrow mb-1">{v.secondary.by_label} de {v.coverage.scope_label}</h2>
                <p className="mb-3 max-w-[85ch] text-caption text-muted">
                  El mismo perímetro, partido por escalafón: un servicio puede ir bien en agregado y tener un nivel entero
                  por debajo. Clica un nivel para filtrar por él sin perder la unidad.
                </p>
                <LevelProfile rows={v.secondary.rows} />
                <DataTable
                  caption={`${v.secondary.by_label} dentro de ${v.coverage.scope_label}`}
                  rows={v.secondary.rows}
                  rowKey={(r) => `sec:${r.label}`}
                  total={v.node}
                  emptyText="Este perímetro no se puede desglosar por escalafón."
                  columns={columnsFor(v.secondary.by, v.secondary.by_label)}
                  minWidth="min-w-[62rem]"
                />
              </section>
            ) : null}

            <p className="mt-3 max-w-[85ch] text-caption text-muted">
              Las filas suman siempre el total del perímetro. El déficit en horas es{" "}
              <span className="num">horas cargadas − objetivo × horas disponibles</span>: mide cuántas horas faltan, no cuántos puntos.
              «~» marca el objetivo dinámico, que por debajo de servicio es una estimación. En cuanto se aplica cualquier filtro deja de
              existir objetivo oficial para ese recorte, así que se usa el dinámico y se dice.
            </p>
          </>
        );
      }}
    </Async>
  );
}
