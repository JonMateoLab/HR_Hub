"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { Async } from "@/components/ui/Async";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader } from "@/components/ui/PageHeader";
import { useCut } from "@/lib/cut";
import { fte, hours, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { BreakdownKey, Evidence, FocusRow, FocusView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** The filters this page accumulates. They all live in the URL, so a view is shareable and the back button works. */
const DETAIL_KEYS = ["level", "country", "mgmt_level", "job_family", "industry"] as const;
type DetailKey = (typeof DETAIL_KEYS)[number];
type FilterKey = "path" | DetailKey;

const BY_HELP: Record<BreakdownKey, string> = {
  org: "Baja un nivel por el árbol de la organización.",
  level: "Los seis grupos de nivel de gestión.",
  country: "España, Portugal y Andorra.",
  mgmt_level: "El nivel fino, de Associate a Senior Managing Director.",
  job_family: "La familia de puesto.",
  industry: "La industria asignada.",
};

/**
 * Saving a view asks ONE question, and it is the one that matters: do you want the result of THIS fortnight, frozen,
 * or a live question that follows the latest cut? They look the same on screen and mean different things, so the choice
 * is made here and never guessed.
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
        <Link href="/mi-panel" className="font-medium text-accent underline decoration-hairline underline-offset-4">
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
      <button
        type="button"
        disabled={state === "saving"}
        onClick={() => void save("pinned")}
        title="Congela el corte: la tarjeta enseñará siempre las cifras de esta quincena."
        className="rounded-full border border-border bg-surface px-2.5 py-1 font-medium text-ink hover:bg-sunken disabled:opacity-50"
      >
        Esta quincena{v.as_of ? ` (${longDate(v.as_of)})` : ""}
      </button>
      <button
        type="button"
        disabled={state === "saving"}
        onClick={() => void save("latest")}
        title="La tarjeta se recalcula sobre el corte más reciente cada vez que abras Mi panel."
        className="rounded-full border border-border bg-surface px-2.5 py-1 font-medium text-ink hover:bg-sunken disabled:opacity-50"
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

/** Where a number comes from: cut, filters, numerator, denominator, formula and the rows that were added up. */
function VerCalculo({ ev, what }: { ev: Evidence; what: string }) {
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
      </div>
    </details>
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
        const columns: Column<FocusRow>[] = [
          {
            key: "name",
            header: v.by_label,
            label: v.by_label,
            sort: (r) => r.label,
            render: (r) => {
              if (r.direct) return <span className="italic text-muted">(directos)</span>;
              const target =
                v.by === "org"
                  ? linkTo({ path: r.path ?? null, by: nextBy("org", Boolean(r.has_children)) })
                  : linkTo({ [v.by]: r.filter_value ?? r.label, by: nextBy(v.by, false) });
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
            render: (r) => <VerCalculo ev={r.evidence} what={`${r.label} · ${v.by_label}`} />,
          },
        ];

        return (
          <>
            <PageHeader
              title="Foco"
              subtitle={`${PERIOD_LABEL[cut.period]}. Elige una unidad, baja al nivel y al detalle sin perder los filtros, y comprueba de dónde sale cada cifra.`}
            />

            {/* Qué estoy mirando: siempre visible, siempre con la vuelta al total. */}
            <section aria-label="Filtros activos" className="mb-5 rounded-2xl border border-hairline bg-surface p-4 shadow-card">
              <div className="flex flex-wrap items-center gap-2">
                <span className="eyebrow">Estás mirando</span>
                {active.length === 0 ? (
                  <span className="rounded-full bg-sunken px-2.5 py-1 text-caption font-medium text-ink">Total Iberia</span>
                ) : (
                  active.map((c) => (
                    <Link
                      key={`${c.key}-${c.value}`}
                      href={
                        c.key === "path"
                          ? linkTo({ path: c.remove_to || null, by: "org" })
                          : linkTo({ [c.key]: null })
                      }
                      title={`Quitar el filtro ${c.label}: ${c.value}`}
                      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-sunken px-2.5 py-1 text-caption font-medium text-ink hover:border-ink"
                    >
                      <span className="text-muted">{c.label}:</span>
                      {c.value}
                      <span aria-hidden="true" className="text-faint">✕</span>
                    </Link>
                  ))
                )}
                <span className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-2">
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
                </span>
              </div>
              <p className="mt-2 text-caption text-muted">
                Corte del {longDate(v.as_of)} · {PERIOD_LABEL[cut.period]} ·{" "}
                <strong className="text-ink">
                  {fte(v.coverage.fte).text} de {fte(v.coverage.fte_total).text} FTE de Iberia
                </strong>{" "}
                ({pct(v.coverage.share).text} del perímetro cargado)
                {v.is_total ? "" : ". Esta cifra NO es el total de Iberia."}
              </p>
            </section>

            {/* El perímetro, con sus cuatro cifras y su evidencia. */}
            <section aria-label="Cifras del perímetro" className="mb-6">
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <KpiTile label="Chargeability" value={pct(v.node.chg).text} sub={<GoalBadge source={v.node.goal_source} />} />
                <KpiTile label="Objetivo" value={pct(v.node.goal).text} sub={<span>vs objetivo: <Delta value={v.node.var_pp} /></span>} />
                <KpiTile
                  label="Déficit en horas"
                  value={hours(v.node.deficit_hrs).text}
                  sub="horas que faltan para el objetivo"
                />
                <KpiTile label="Monetizada" value={<Delta value={v.node.mon_var_kusd} unit="kusd" />} sub="frente al objetivo dinámico" />
              </div>
              <VerCalculo ev={v.node.evidence} what={v.coverage.scope_label} />
            </section>

            <Rankings v={v} />

            {/* Desglose: a qué dimensión bajo ahora. Las ya filtradas no se ofrecen. */}
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <span className="eyebrow">Desglosar por</span>
              {v.breakdowns
                .filter((b) => b.key === "org" || !details[b.key as DetailKey])
                .map((b) => (
                  <Link
                    key={b.key}
                    href={linkTo({ by: b.key })}
                    aria-current={b.key === v.by ? "page" : undefined}
                    title={BY_HELP[b.key]}
                    className={`rounded-full border px-3 py-1 text-caption font-medium ${
                      b.key === v.by ? "border-accent bg-accent text-on-accent" : "border-border bg-surface text-muted hover:text-ink"
                    }`}
                  >
                    {b.label}
                  </Link>
                ))}
            </div>

            <DataTable
              caption={`${v.by_label} dentro de ${v.coverage.scope_label}`}
              rows={v.rows}
              rowKey={(r) => r.path ?? `${r.filter_key}:${r.label}`}
              total={v.node}
              initialSort={{ key: "deficit", dir: "asc" }}
              emptyText="Este perímetro no se puede desglosar más por esta dimensión."
              columns={columns}
              minWidth="min-w-[62rem]"
            />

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
