"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Delta } from "@/components/ui/Delta";
import { AREA } from "@/lib/cut";
import { isNum, longDate, pct } from "@/lib/format";
import type { ReportPoint, ReportView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/**
 * El menú inicial del hub: las áreas de RR. HH. de Iberia, una tarjeta cada una.
 *
 * Regla de la pantalla: **solo enseña cifras el área que este repositorio calcula**. Las demás son proyectos de otros
 * equipos y figuran por su nombre, sin un número, hasta que se integren de verdad. Un hub que inventa el titular de un
 * área que no tiene motor detrás deja de ser útil el primer día que alguien lo comprueba.
 */

interface Area {
  nombre: string;
  que: string;
  icono: ReactNode;
  /** Solo las áreas integradas en este repositorio tienen enlace; las demás, ninguno. */
  href?: string;
  /**
   * El titular del área, y lo pone el ÁREA: cada una sabe a qué motor preguntar y qué cifra es la suya. Sin enlace no
   * hay titular, que es la misma regla dicha en código: lo que este repositorio no calcula, aquí no enseña un número.
   */
  titular?: () => ReactNode;
}

const trazo = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.7,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

const AREAS: Area[] = [
  {
    nombre: "Chargeability",
    que: "Cuánto del tiempo disponible se factura, dónde falta y con qué evidencia.",
    href: AREA,
    titular: TitularChargeability,
    icono: (
      <svg className="size-5" viewBox="0 0 24 24" aria-hidden="true" {...trazo}>
        <path d="M3 17l5-6 4 3 7-9" />
        <path d="M15 5h4v4" />
      </svg>
    ),
  },
  {
    nombre: "HC Plan",
    que: "El plan de plantilla del año: altas, salidas, promociones y a dónde lleva.",
    icono: (
      <svg className="size-5" viewBox="0 0 24 24" aria-hidden="true" {...trazo}>
        <circle cx="9" cy="8" r="3" />
        <path d="M3 19c0-3.3 2.7-6 6-6s6 2.7 6 6" />
        <path d="M17 8v6M14 11h6" />
      </svg>
    ),
  },
  {
    nombre: "Supply & Demand",
    que: "Qué capacidad hay y qué se está pidiendo, lado a lado.",
    icono: (
      <svg className="size-5" viewBox="0 0 24 24" aria-hidden="true" {...trazo}>
        <path d="M4 7h9M4 12h6M4 17h9" />
        <path d="M16 6l4 3-4 3M20 15l-4 3" />
      </svg>
    ),
  },
  {
    nombre: "Talent Acquisition",
    que: "El embudo de incorporaciones, desde la vacante hasta la firma.",
    icono: (
      <svg className="size-5" viewBox="0 0 24 24" aria-hidden="true" {...trazo}>
        <circle cx="10" cy="10" r="6" />
        <path d="M15 15l5 5" />
        <path d="M8 10l1.5 1.5L12.5 8" />
      </svg>
    ),
  },
  {
    nombre: "Learning",
    que: "Formación hecha y certificaciones, por unidad y por nivel.",
    icono: (
      <svg className="size-5" viewBox="0 0 24 24" aria-hidden="true" {...trazo}>
        <path d="M3 9l9-4 9 4-9 4-9-4z" />
        <path d="M7 11.5V16c0 1.2 2.2 2.5 5 2.5s5-1.3 5-2.5v-4.5" />
        <path d="M21 9v5" />
      </svg>
    ),
  },
];

/**
 * La tendencia por corte, del tamaño de un sello: da la FORMA, no la cifra —para la cifra se entra—. El objetivo va
 * detrás, de puntos y en gris, para que se vea si la línea va por encima o por debajo sin tener que leer un eje.
 */
function Sparkline({ points }: { points: ReportPoint[] }) {
  const chg = points.map((p) => p.chg);
  const goal = points.map((p) => p.goal);
  const valores = [...chg, ...goal].filter(isNum);
  if (chg.filter(isNum).length < 2) return null;
  const min = Math.min(...valores);
  const max = Math.max(...valores);
  const span = max - min || 1;
  const [W, H, M] = [120, 40, 3];
  const x = (i: number) => M + (i * (W - 2 * M)) / Math.max(points.length - 1, 1);
  const y = (v: number) => H - M - ((v - min) / span) * (H - 2 * M);
  const traza = (serie: (number | null)[]) => {
    let d = "";
    serie.forEach((v, i) => {
      if (isNum(v)) d += `${d ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    });
    return d;
  };
  const ultimo = chg.reduce<number>((acc, v, i) => (isNum(v) ? i : acc), -1);
  const cima = chg[ultimo];
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="h-10 w-28 shrink-0"
      preserveAspectRatio="none"
      role="img"
      aria-label="Tendencia por corte, con su objetivo"
    >
      <path d={traza(goal)} fill="none" stroke="rgb(var(--rgb-muted))" strokeWidth="1.5" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
      <path d={traza(chg)} fill="none" stroke="rgb(var(--rgb-accent))" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      {isNum(cima) ? <circle cx={x(ultimo)} cy={y(cima)} r="3" fill="rgb(var(--rgb-accent))" /> : null}
    </svg>
  );
}

/** El titular del área que sí está construida. Si el motor no responde, la tarjeta sigue llevando a su sitio. */
function TitularChargeability() {
  const state = useApi<ReportView>("/api/cargable/report", { period: "PTD" });
  const data = state.data;
  if (!data) {
    return (
      <p className="mt-3 text-caption text-muted">
        {state.loading ? "Cargando el último corte…" : "Sin conexión con el motor; el área sigue abierta."}
      </p>
    );
  }
  const fila = data.headline.PTD;
  return (
    <div className="mt-3 flex items-end justify-between gap-3">
      <span className="flex flex-col gap-1">
        <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <span className="num text-[1.5rem] font-semibold leading-none tracking-tight text-ink">{pct(fila.chg).text}</span>
          <span className="text-caption">
            <Delta value={fila.var_pp} /> <span className="text-muted">vs objetivo</span>
          </span>
        </span>
        <span className="text-caption text-muted">PTD · {longDate(data.as_of)}</span>
      </span>
      <Sparkline points={data.trend.points} />
    </div>
  );
}

function Tarjeta({ area }: { area: Area }) {
  const marco = "group relative flex min-h-[7.5rem] flex-col rounded-xl border bg-surface p-4 shadow-card";
  if (!area.href) {
    return (
      <article aria-label={`${area.nombre} · aún no integrada`} className={`${marco} border-dashed border-border bg-surface/60`}>
        <div className="flex items-start justify-between gap-3">
          <span aria-hidden="true" className="grid size-10 place-items-center rounded-lg bg-canvas text-muted ring-1 ring-inset ring-hairline">
            {area.icono}
          </span>
          <span className="pill pill-state border-hairline font-normal text-muted">Aún no integrada</span>
        </div>
        <h2 className="mt-3 text-[1.0625rem] font-semibold tracking-tight text-ink">{area.nombre}</h2>
        <p className="mt-1 text-caption text-muted">{area.que}</p>
      </article>
    );
  }
  return (
    <Link
      href={area.href}
      className={`${marco} border-border transition duration-200 hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-pop focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
    >
      <div className="flex items-start justify-between gap-3">
        <span aria-hidden="true" className="grid size-10 place-items-center rounded-lg bg-accent text-on-accent">
          {area.icono}
        </span>
        <span className="pill pill-state border-hairline font-normal text-muted">En marcha</span>
      </div>
      <h2 className="mt-3 flex items-center gap-1.5 text-[1.0625rem] font-semibold tracking-tight text-ink">
        {area.nombre}
        <span aria-hidden="true" className="text-accent transition-transform group-hover:translate-x-1">
          →
        </span>
      </h2>
      <p className="mt-1 text-caption text-muted">{area.que}</p>
      {area.titular ? <area.titular /> : null}
    </Link>
  );
}

export function HubPage() {
  const integradas = AREAS.filter((a) => a.href).length;
  return (
    <div className="flex min-h-screen flex-col">
      {/* La banda de marca es la misma que la del portal (ADR-0047 §1): el único fondo oscuro, y aquí dice de quién
          es la casa antes de que se elija un área. */}
      <header className="bg-accent-deep">
        <div className="mx-auto flex w-full max-w-[1180px] items-center justify-between gap-4 px-4 py-4 md:px-6">
          <span className="flex items-center gap-2.5">
            <span aria-hidden="true" className="grid size-8 place-items-center rounded-lg bg-on-accent-deep text-accent">
              <svg className="size-[18px]" viewBox="0 0 24 24" aria-hidden="true" {...trazo} strokeWidth={1.9}>
                <circle cx="9" cy="8" r="3" />
                <path d="M3 19c0-3.3 2.7-6 6-6s6 2.7 6 6" />
                <circle cx="17" cy="9" r="2.2" />
                <path d="M16 14c2.8 0 5 1.9 5 4.5" />
              </svg>
            </span>
            <span className="text-body font-semibold tracking-tight text-on-accent-deep">HR Hub · Iberia</span>
          </span>
          <span className="num text-caption text-on-accent-deep/70">
            {integradas} de {AREAS.length} áreas integradas
          </span>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1180px] flex-1 px-4 pb-10 md:px-6">
        <h1 className="mb-5 mt-6 text-[1.625rem] font-semibold leading-tight tracking-tight text-ink md:text-[2rem]">
          Las cifras de RR. HH. de Iberia, <span className="text-accent">en un solo sitio.</span>
        </h1>
        <section aria-label="Áreas de RR. HH." className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {AREAS.map((a) => (
            <Tarjeta key={a.nombre} area={a} />
          ))}
          <div className="flex min-h-[7.5rem] flex-col items-center justify-center rounded-xl border border-dashed border-border px-4 py-4 text-center">
            <span aria-hidden="true" className="grid size-10 place-items-center rounded-full bg-canvas text-xl text-muted ring-1 ring-inset ring-hairline">
              +
            </span>
            <p className="mt-2 text-body font-semibold text-ink">Más áreas por venir</p>
            <p className="mt-0.5 text-caption text-muted">Aparecen aquí según se integran</p>
          </div>
        </section>
      </main>
      <footer className="border-t border-hairline px-4 py-4 text-caption text-muted md:px-6">
        <p className="mx-auto max-w-[1180px]">
          Datos locales: no salen de esta máquina. Cada cifra la calcula el motor de su área; un área sin motor aquí no
          enseña ninguna.
        </p>
      </footer>
    </div>
  );
}
