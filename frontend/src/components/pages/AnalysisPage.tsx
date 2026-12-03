"use client";

import Link from "next/link";
import { Async } from "@/components/ui/Async";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader } from "@/components/ui/PageHeader";
import { useCut } from "@/lib/cut";
import { CATEGORY_LABEL, fte, hours, longDate, pct, pp, PERIOD_LABEL } from "@/lib/format";
import type { Analysis, ChronicityRow, MisleadingRow, MixRow, PriorityRow } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** Una etiqueta corta: lo que hay que saber de un nodo antes de leer sus cifras. */
function Tag({ tone, children, title }: { tone: "bad" | "warn" | "good" | "flat"; children: string; title?: string }) {
  const cls = {
    bad: "border-status-bad text-status-bad",
    warn: "border-status-mid text-status-mid",
    good: "border-hairline text-positive",
    flat: "border-hairline text-muted",
  }[tone];
  return (
    <span title={title} className={`whitespace-nowrap rounded-sm border px-1 py-px text-[0.6875rem] font-medium ${cls}`}>
      {children}
    </span>
  );
}

/** La secuencia del gap, corte a corte: la cifra de cada quincena, no un resumen de ella. */
function Series({ row }: { row: ChronicityRow }) {
  return (
    <span className="num inline-flex gap-1.5 text-caption">
      {row.series.map((p) => (
        <span
          key={p.as_of ?? "x"}
          title={p.as_of ? `${longDate(p.as_of)}: ${pct(p.chg).text} frente a ${pct(p.goal).text}` : "sin datos"}
          className={
            p.var_pp === null
              ? "text-faint"
              : p.var_pp < -1
                ? "font-semibold text-negative"
                : p.var_pp > 1
                  ? "text-positive"
                  : "text-muted"
          }
        >
          {p.var_pp === null ? "·" : p.var_pp.toFixed(1).replace(".", ",").replace("-", "−")}
        </span>
      ))}
    </span>
  );
}

/** Cuánto se mueve ese nodo por corte: dice si el último salto es excepcional PARA ÉL o es lo de siempre. */
function NoiseNote({ row }: { row: ChronicityRow }) {
  const n = row.noise;
  if (n.sigma_pp === null) return <span className="text-faint">—</span>;
  return (
    <span
      className="num text-caption text-muted"
      title={`Este nodo se mueve ±${n.sigma_pp.toFixed(1).replace(".", ",")} pp de un corte al siguiente. Último salto: ${pp(n.last_step_pp).text}.`}
    >
      ±{n.sigma_pp.toFixed(1).replace(".", ",")} pp
      {n.within_noise === false ? <strong className="ml-1 text-ink">!</strong> : null}
    </span>
  );
}

const focusHref = (href: (p: string, q?: Record<string, string | null>) => string, path: string) =>
  href("/foco", { path, by: "level" });

/** 1. La lista que Foco no se atreve a dar: a quién reviso primero, y por qué. */
function Priorities({ data, hrefOf }: { data: Analysis["priorities"]; hrefOf: ReturnType<typeof useCut>["href"] }) {
  const columns: Column<PriorityRow>[] = [
    {
      key: "name",
      header: "Nodo",
      sort: (r) => r.label,
      render: (r) => (
        <span className="flex flex-wrap items-center gap-1.5">
          <Link href={focusHref(hrefOf, r.path)} className="font-medium underline decoration-hairline underline-offset-4 hover:decoration-ink">
            {r.label}
          </Link>
          {r.chronic ? <Tag tone="bad" title={`Por debajo en los ${r.cuts_present} cortes en los que aparece`}>crónico</Tag> : null}
          {r.new ? <Tag tone="warn" title="Solo ha caído en el último corte">nuevo</Tag> : null}
          {r.trend.label === "mejora" ? <Tag tone="good" title={`Mejora ${pp(r.trend.change_pp).text} desde el primer corte`}>mejora</Tag> : null}
          {r.trend.label === "empeora" ? <Tag tone="bad" title={`Empeora ${pp(r.trend.change_pp).text} desde el primer corte`}>empeora</Tag> : null}
        </span>
      ),
    },
    {
      key: "persistent",
      header: "Horas sostenidas",
      label: "Horas de déficit sostenidas",
      align: "right",
      sort: (r) => r.persistent_hrs,
      render: (r) => <span className="num font-semibold text-negative">{hours(r.persistent_hrs).text}</span>,
    },
    { key: "deficit", header: "Déficit", label: "Déficit en horas del último corte", align: "right", sort: (r) => r.deficit_hrs, render: (r) => hours(r.deficit_hrs).text },
    { key: "cuts", header: "Cortes", label: "Cortes por debajo del objetivo", align: "right", sort: (r) => r.cuts_below, render: (r) => `${r.cuts_below}/${r.cuts_present}` },
    { key: "fte", header: "FTE", align: "right", sort: (r) => r.fte, render: (r) => fte(r.fte).text },
    {
      key: "chg",
      header: "Chargeability",
      align: "right",
      sort: (r) => r.chg,
      render: (r) => (
        <span className="inline-flex items-center justify-end gap-2">
          {pct(r.chg).text}
          <GoalBadge source={r.goal_source} />
        </span>
      ),
    },
    { key: "var", header: "vs objetivo", label: "Variación frente al objetivo", align: "right", sort: (r) => r.var_pp, render: (r) => <Delta value={r.var_pp} /> },
    {
      key: "why",
      header: "De qué está hecho",
      render: (r) => (
        <span className="text-caption text-muted">
          {r.category ? (
            <>
              le sobra <strong className="text-ink">{r.category.category}</strong> ({pp(r.category.diff_pp).text} frente a Iberia)
              <span className="sr-only"> — {CATEGORY_LABEL[r.category.category]}</span>
            </>
          ) : (
            "sin una categoría que destaque"
          )}
          {typeof r.bench_fte === "number" ? ` · ${fte(r.bench_fte).text} FTE sin asignar` : ""}
        </span>
      ),
    },
  ];
  return (
    <section aria-label="A quién revisar primero" className="mb-8">
      <h2 className="text-title font-semibold tracking-tight text-ink">A quién reviso primero</h2>
      <p className="mb-3 mt-1 max-w-[85ch] text-body text-muted">
        Una sola lista, con el criterio escrito: <strong className="text-ink">{data.criterion_label}</strong>. Son las horas que faltan,
        descontadas si el problema es de un corte suelto. El déficit crudo va al lado para poder discrepar del orden, y cada fila lleva
        de qué está hecho su tiempo no cargable.
      </p>
      <DataTable
        caption={`Nodos por horas de déficit sostenidas · ${data.rows.length} de ${data.total_nodes} por debajo del objetivo`}
        rows={data.rows}
        rowKey={(r) => r.path}
        initialSort={{ key: "persistent", dir: "asc" }}
        emptyText="Ningún nodo con al menos 30 FTE está por debajo de su objetivo en este corte."
        columns={columns}
        minWidth="min-w-[72rem]"
      />
    </section>
  );
}

/** 2. Crónico o de hoy: la misma pregunta que hace cualquiera en una reunión y que una foto no contesta. */
function Chronicity({ data, hrefOf }: { data: Analysis["chronicity"]; hrefOf: ReturnType<typeof useCut>["href"] }) {
  const columns: Column<ChronicityRow>[] = [
    {
      key: "name",
      header: "Nodo",
      sort: (r) => r.label,
      render: (r) => (
        <span className="flex flex-wrap items-center gap-1.5">
          <Link href={focusHref(hrefOf, r.path)} className="font-medium underline decoration-hairline underline-offset-4 hover:decoration-ink">
            {r.label}
          </Link>
          {r.chronic ? <Tag tone="bad">crónico</Tag> : null}
          {r.new ? <Tag tone="warn">nuevo</Tag> : null}
        </span>
      ),
    },
    { key: "cuts", header: "Cortes", label: "Cortes por debajo", align: "right", sort: (r) => r.cuts_below, render: (r) => `${r.cuts_below}/${r.cuts_present}` },
    {
      key: "series",
      header: `Gap por corte (pp)`,
      label: "Variación frente al objetivo en cada corte",
      render: (r) => <Series row={r} />,
    },
    { key: "worst", header: "Peor", label: "Peor gap de la serie", align: "right", sort: (r) => r.worst_pp, render: (r) => <Delta value={r.worst_pp} /> },
    {
      key: "trend",
      header: "Tendencia",
      sort: (r) => r.trend.change_pp,
      render: (r) =>
        r.trend.label ? (
          <span className="flex items-center gap-1.5">
            <Tag tone={r.trend.label === "mejora" ? "good" : r.trend.label === "empeora" ? "bad" : "flat"}>{r.trend.label}</Tag>
            <span className="num text-caption text-muted">{pp(r.trend.change_pp).text}</span>
          </span>
        ) : (
          <span className="text-faint">—</span>
        ),
    },
    { key: "noise", header: "Su ruido", label: "Cuánto se mueve de un corte al siguiente", align: "right", render: (r) => <NoiseNote row={r} /> },
    { key: "deficit", header: "Déficit", label: "Déficit en horas del último corte", align: "right", sort: (r) => r.deficit_hrs, render: (r) => hours(r.deficit_hrs).text },
    { key: "fte", header: "FTE", align: "right", sort: (r) => r.fte, render: (r) => fte(r.fte).text },
  ];
  return (
    <section aria-label="Crónico o de hoy" className="mb-8">
      <h2 className="text-title font-semibold tracking-tight text-ink">¿Es de siempre o es de hoy?</h2>
      <p className="mb-3 mt-1 max-w-[85ch] text-body text-muted">
        El gap de cada nodo en los {data.cuts.length} cortes publicados. Un nodo que lleva cinco cortes hundido y otro que acaba de caer
        piden conversaciones distintas, y en una sola foto se ven iguales. <strong className="text-ink">{data.summary.chronic}</strong>{" "}
        llevan por debajo todos los cortes en los que aparecen, <strong className="text-ink">{data.summary.improving}</strong> mejoran y{" "}
        <strong className="text-ink">{data.summary.worsening}</strong> empeoran. «Por debajo» es un gap peor que{" "}
        <span className="num">−{data.below_pp.toFixed(1).replace(".", ",")} pp</span>; se dejan fuera los nodos de menos de{" "}
        {fte(data.min_fte).text} FTE, donde un par de ausencias mueve varios puntos.
      </p>
      <DataTable
        caption={`Gap frente al objetivo en cada corte · ${data.rows.length} nodos`}
        rows={data.rows}
        rowKey={(r) => r.path}
        emptyText="No hay nodos con suficiente tamaño y objetivo en este periodo."
        columns={columns}
        minWidth="min-w-[72rem]"
      />
      <p className="mt-3 max-w-[85ch] text-caption text-muted">
        «Su ruido» es lo que ese nodo se mueve de un corte al siguiente (desviación típica de los saltos): un «!» marca que el último
        salto es excepcional para él. No cambia ningún umbral —los de las alertas siguen siendo provisionales— pero evita tratar igual a
        una unidad que oscila ±8 pp cada quincena y a una que no se mueve nunca.
      </p>
    </section>
  );
}

/** 3. Mix frente a tasa: la pregunta que sigue a cualquier «hemos subido». */
function Mix({ data }: { data: Analysis["mix"] }) {
  if (!data.available) {
    return (
      <section aria-label="Mix frente a tasa" className="mb-8">
        <h2 className="text-title font-semibold tracking-tight text-ink">¿Hemos mejorado o ha cambiado la composición?</h2>
        <p className="mt-1 text-body text-muted">No se puede calcular: {data.reason}.</p>
      </section>
    );
  }
  const columns: Column<MixRow>[] = [
    { key: "name", header: "Unidad", sort: (r) => r.label, render: (r) => <span className="font-medium">{r.label}</span> },
    { key: "total", header: "Aporta", label: "Puntos que aporta al total", align: "right", sort: (r) => r.total_pp, render: (r) => <Delta value={r.total_pp} /> },
    { key: "rate", header: "Por tasa", label: "Aportación por su propio cargable", align: "right", sort: (r) => r.rate_pp, render: (r) => <Delta value={r.rate_pp} /> },
    { key: "mix", header: "Por mix", label: "Aportación por su cambio de peso", align: "right", sort: (r) => r.mix_pp, render: (r) => <Delta value={r.mix_pp} /> },
    {
      key: "chg",
      header: "Su cargable",
      align: "right",
      sort: (r) => r.chg_change_pp,
      render: (r) => (
        <span className="num">
          {pct(r.prev_chg).text} → {pct(r.chg).text}
        </span>
      ),
    },
    {
      key: "weight",
      header: "Su peso",
      label: "Peso en horas disponibles",
      align: "right",
      sort: (r) => r.weight_change_pp,
      render: (r) => (
        <span className="num">
          {pct(r.prev_weight).text} → {pct(r.weight).text}
        </span>
      ),
    },
    { key: "fte", header: "FTE", align: "right", sort: (r) => r.fte, render: (r) => fte(r.fte).text },
  ];
  return (
    <section aria-label="Mix frente a tasa" className="mb-8">
      <h2 className="text-title font-semibold tracking-tight text-ink">¿Hemos mejorado o ha cambiado la composición?</h2>
      <p className="mb-4 mt-1 max-w-[85ch] text-body text-muted">
        Del corte del {longDate(data.prev_as_of)} al del {longDate(data.as_of)}, Iberia pasa de{" "}
        <span className="num">{pct(data.prev_chg).text}</span> a <span className="num">{pct(data.chg).text}</span>. Esa variación se parte
        en dos: lo que cada unidad ha mejorado o empeorado (<strong className="text-ink">tasa</strong>) y cómo se ha movido el peso entre
        unidades (<strong className="text-ink">mix</strong>). Son conversaciones distintas y la cifra agregada no las distingue.
      </p>
      <div className="mb-4 grid grid-cols-2 gap-4 md:grid-cols-4">
        <KpiTile label="Variación total" value={<Delta value={data.change_pp} />} sub={`${longDate(data.prev_as_of)} → ${longDate(data.as_of)}`} />
        <KpiTile label="Por tasa" value={<Delta value={data.rate_pp} />} sub="cada unidad, con su peso de ahora" />
        <KpiTile label="Por mix" value={<Delta value={data.mix_pp} />} sub="el peso se mueve entre unidades" />
        <KpiTile
          label="Sin asignar a nadie"
          value={<Delta value={data.residual_pp} />}
          sub="unidades que entran o salen, y las no mostradas"
        />
      </div>
      <p className="mb-3 max-w-[85ch] text-body text-ink">
        Lo que manda esta quincena es la <strong>{data.driver}</strong>.
      </p>
      <DataTable
        caption="Aportación de cada unidad a la variación de Iberia"
        rows={data.rows}
        rowKey={(r) => r.label}
        initialSort={{ key: "total", dir: "asc" }}
        emptyText="No hay unidades presentes en los dos cortes."
        columns={columns}
        minWidth="min-w-[64rem]"
      />
      <p className="mt-3 max-w-[85ch] text-caption text-muted">
        Los tres términos suman exactamente la variación total, que se toma del total real y no de la suma de las partes: lo que no cuadra
        se declara en «sin asignar a nadie» en vez de repartirse a escondidas. Una unidad puede mejorar su propio cargable y aun así restar,
        si pierde peso.
      </p>
    </section>
  );
}

/** 4. Lo que un agregado sano no deja ver. */
function Misleading({ data, hrefOf }: { data: Analysis["misleading"]; hrefOf: ReturnType<typeof useCut>["href"] }) {
  const columns: Column<MisleadingRow>[] = [
    {
      key: "name",
      header: "Servicio",
      sort: (r) => r.label,
      render: (r) => (
        <span className="flex flex-wrap items-center gap-1.5">
          <Link href={focusHref(hrefOf, r.path)} className="font-medium underline decoration-hairline underline-offset-4 hover:decoration-ink">
            {r.label}
          </Link>
          {r.looks_fine ? <Tag tone="warn" title="Su agregado está en objetivo: lo de dentro no se ve desde fuera">parece sano</Tag> : null}
        </span>
      ),
    },
    { key: "var", header: "Agregado", label: "Variación del agregado frente al objetivo", align: "right", sort: (r) => r.var_pp, render: (r) => <Delta value={r.var_pp} /> },
    {
      key: "hidden",
      header: "Déficit interno",
      label: "Déficit bruto de sus unidades por debajo",
      align: "right",
      sort: (r) => r.hidden_hrs,
      render: (r) => <span className="num font-semibold text-negative">{hours(r.hidden_hrs).text}</span>,
    },
    { key: "children", header: "Unidades", label: "Unidades por debajo del total evaluado", align: "right", sort: (r) => r.children_below, render: (r) => `${r.children_below}/${r.children}` },
    {
      key: "worst",
      header: "Peor unidad",
      render: (r) => (
        <span className="text-caption">
          <Link href={focusHref(hrefOf, r.worst_child.path)} className="font-medium underline decoration-hairline underline-offset-4">
            {r.worst_child.label}
          </Link>
          <span className="ml-1.5 text-muted">
            <Delta value={r.worst_child.var_pp} /> · {hours(r.worst_child.deficit_hrs).text} · {fte(r.worst_child.fte).text} FTE
          </span>
        </span>
      ),
    },
    { key: "fte", header: "FTE", align: "right", sort: (r) => r.fte, render: (r) => fte(r.fte).text },
  ];
  return (
    <section aria-label="Agregados que esconden" className="mb-8">
      <h2 className="text-title font-semibold tracking-tight text-ink">Qué esconde un agregado sano</h2>
      <p className="mb-3 mt-1 max-w-[85ch] text-body text-muted">
        El déficit <strong className="text-ink">bruto</strong> que cada servicio tiene dentro: solo sus unidades por debajo, sin restarles
        las que van por encima. El agregado publica el neto, que es la cifra correcta para saber cómo va el servicio y la peor posible para
        saber a cuántos equipos hay que ir a ver.
      </p>
      <DataTable
        caption="Servicios ordenados por el déficit que esconden"
        rows={data.rows}
        rowKey={(r) => r.path}
        initialSort={{ key: "hidden", dir: "asc" }}
        emptyText="No hay servicios con unidades suficientes para comparar."
        columns={columns}
        minWidth="min-w-[66rem]"
      />
    </section>
  );
}

export function AnalysisPage() {
  const cut = useCut();
  // El análisis es la serie entera: no depende del corte elegido arriba, solo del periodo. Y se dice.
  const state = useApi<Analysis>("/api/cargable/analysis", { period: cut.period });
  return (
    <Async state={state}>
      {(v) => (
        <>
          <PageHeader
            title="Análisis"
            subtitle={`${PERIOD_LABEL[cut.period]}. Lo que una sola foto no dice: si el problema es crónico, si la mejora es real o de composición, qué esconde un agregado sano y a quién revisar primero.`}
          />
          <p className="mb-6 max-w-[85ch] text-caption text-muted">
            Usa los <strong className="text-ink">{v.cuts.length} cortes publicados</strong> ({longDate(v.cuts[0])} →{" "}
            {longDate(v.cuts[v.cuts.length - 1])}), así que no sigue al corte elegido arriba: solo al periodo. Todas las cifras salen del
            mismo motor que el resto del portal; cada nodo enlaza a Foco, donde se puede comprobar de dónde sale cada número.
          </p>
          <Priorities data={v.priorities} hrefOf={cut.href} />
          <Chronicity data={v.chronicity} hrefOf={cut.href} />
          <Mix data={v.mix} />
          <Misleading data={v.misleading} hrefOf={cut.href} />
        </>
      )}
    </Async>
  );
}
