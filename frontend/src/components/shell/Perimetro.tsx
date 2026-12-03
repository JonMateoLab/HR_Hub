"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCut } from "@/lib/cut";

/**
 * El perímetro, dicho una sola vez (ADR-0050).
 *
 * Las dos piezas que toda pantalla con perímetro enseña igual: **qué estás mirando** —las piezas puestas, cada una con
 * su aspa— y **por qué puedes filtrar** —lo que sigue existiendo con el resto puesto—. Antes cada pantalla tenía las
 * suyas: el Resumen ofrecía país y servicio con un componente, Foco seis filtros con otro, y las dos dibujaban la
 * selección de forma distinta aunque significara lo mismo.
 *
 * El servidor manda las dos cosas ya resueltas (`filters.chips` y `filters.options`, idénticas en `/report` y en
 * `/focus`), así que aquí no se decide nada: solo se pinta y se enlaza.
 */

export const CLAVES_DETALLE = ["level", "country", "mgmt_level", "job_family", "industry"] as const;
export type ClaveDetalle = (typeof CLAVES_DETALLE)[number];

export const ETIQUETA_DETALLE: Record<ClaveDetalle, string> = {
  level: "Management Level Group",
  country: "País",
  mgmt_level: "Management Level",
  job_family: "Job Family Group",
  industry: "Industria",
};

export interface Chip {
  key: string;
  label: string;
  value: string;
  remove_to?: string | null;
}

export type OpcionesPerimetro = Partial<Record<ClaveDetalle | "l3", string[]>>;

/**
 * Lo que una sección repone cuando CAMBIA LA UNIDAD. Foco vuelve a `by=org`, porque un desglose por nivel no
 * significa lo mismo en otra unidad; el Resumen no repone nada.
 */
type Extra = Record<string, string | null | undefined>;

/**
 * «Estás mirando»: el perímetro en piezas que se pueden quitar.
 *
 * Quitar un trozo del camino del árbol devuelve al nodo padre (`remove_to`), no al total: si estás en
 * «Digital Core > AI and Data» y quitas el segundo, te quedas en Digital Core.
 */
export function PerimetroChips({ chips, ruta, alCambiarUnidad = {} }: { chips: Chip[]; ruta: string; alCambiarUnidad?: Extra }) {
  const cut = useCut();
  if (chips.length === 0) return <span className="pill pill-tag">Total Iberia</span>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {chips.map((c) => (
        <Link
          key={`${c.key}-${c.value}`}
          href={cut.href(ruta, c.key === "path" ? { ...alCambiarUnidad, path: c.remove_to || null } : { [c.key]: null })}
          title={`Quitar el filtro ${c.label}: ${c.value}`}
          className="pill pill-filter"
        >
          <span className="text-accent-deep/70">{c.label}:</span>
          {c.value}
          <span aria-hidden="true" className="text-accent-deep/60">
            ✕
          </span>
        </Link>
      ))}
    </div>
  );
}

/** Un filtro del lateral. Las opciones son las que SIGUEN existiendo con los demás filtros puestos. */
function Selector({
  label,
  value,
  options,
  onChange,
  allLabel,
}: {
  label: string;
  value: string | null;
  options: string[];
  onChange: (value: string | null) => void;
  allLabel: string;
}) {
  if (options.length === 0) return null;
  const known = value === null || options.includes(value);
  return (
    <label className="block text-caption text-muted">
      {label}
      <select
        aria-label={label}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        className="mt-0.5 h-9 w-full rounded-md border border-border bg-surface px-2 text-body text-ink"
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

/**
 * «Filtrar por»: la unidad y los cinco detalles, con lo que todavía se puede elegir.
 *
 * `alCambiarUnidad` es lo que la sección repone al elegir otra unidad.
 */
export function PerimetroFiltros({ options, alCambiarUnidad = {} }: { options: OpcionesPerimetro; alCambiarUnidad?: Extra }) {
  const cut = useCut();
  const search = useSearchParams();
  const path = search.get("path") ?? "";
  return (
    <div className="space-y-2">
      <Selector
        label="Unidad (servicio L3)"
        value={path ? (path.split(" > ")[0] ?? null) : null}
        options={options.l3 ?? []}
        onChange={(value) => cut.update({ ...alCambiarUnidad, path: value })}
        allLabel="Todas las unidades"
      />
      {CLAVES_DETALLE.map((k) => (
        <Selector
          key={k}
          label={ETIQUETA_DETALLE[k]}
          value={search.get(k)}
          options={options[k] ?? []}
          onChange={(value) => cut.update({ [k]: value })}
          allLabel={`Todos · ${ETIQUETA_DETALLE[k].toLowerCase()}`}
        />
      ))}
      {path.includes(" > ") ? (
        <p className="pt-1 text-caption text-muted">
          Estás dentro de <span className="text-ink">{path}</span>: elegir otra unidad te lleva a su raíz.
        </p>
      ) : null}
    </div>
  );
}

/**
 * Lo que una pantalla NO puede aplicar del perímetro, dicho en vez de ignorado en silencio.
 *
 * Horas y Explorar entienden el nodo del árbol pero no los filtros de detalle: sus motores cortan por unidad. Callar
 * eso sería lo peor de los dos mundos —el perímetro viaja, la pantalla lo ignora y las cifras no cuadran con las de
 * la sección anterior sin que nada lo explique—.
 */
export function PerimetroNoAplica({ que }: { que: string }) {
  const search = useSearchParams();
  const fuera = CLAVES_DETALLE.filter((k) => search.get(k));
  if (fuera.length === 0) return null;
  return (
    <p className="mb-4 rounded-md border border-hairline bg-sunken px-3 py-2 text-caption text-muted">
      Del perímetro, aquí no se aplica{" "}
      <span className="text-ink">
        {fuera.map((k) => `${ETIQUETA_DETALLE[k].toLowerCase()} (${search.get(k)})`).join(" ni ")}
      </span>
      : {que}
    </p>
  );
}
