"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { AREA, areaPath, useCut } from "@/lib/cut";
import { longDate } from "@/lib/format";
import type { Cuts, Period } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { Segmented } from "@/components/ui/Controls";
import { ScrollX } from "@/components/ui/ScrollX";
import { SIDE_PANEL_ID, SIDE_PANEL_MOBILE_ID } from "@/components/ui/SidePanel";

/**
 * Las secciones del portal, en DOS bloques (ADR-0049).
 *
 * Arriba las cuatro con las que se empieza una pregunta —el resumen, el perímetro, la serie y preguntar—, que son las
 * que alguien abre sin saber todavía qué busca. Debajo, separadas por su rótulo, las que se usan cuando ya se sabe:
 * el árbol, la serie por corte, lo que ha saltado y publicar un extracto. Antes eran ocho seguidas y la primera y la
 * octava pesaban igual, así que la lista había que LEERLA entera para elegir.
 *
 * «Calidad» y «Mi panel» siguen sin estar aquí a propósito: la primera es una consulta técnica (qué se leyó del
 * fichero y qué comprobaciones pasó) y la segunda son vistas que uno se guarda, no una vista de negocio. Las dos
 * viven en el pie, donde se consultan sin competir con las cifras.
 */
const NAV = [
  {
    titulo: "Para empezar",
    items: [
      { href: "/", label: "Resumen" },
      { href: "/foco", label: "Foco" },
      { href: "/analisis", label: "Análisis" },
      { href: "/ask", label: "Consulta" },
    ],
  },
  {
    titulo: "Y además",
    items: [
      { href: "/explorar", label: "Explorar" },
      { href: "/evolucion", label: "Evolución" },
      { href: "/alertas", label: "Alertas" },
      { href: "/cargar", label: "Cargar" },
    ],
  },
] as const;

/**
 * La marca, sobre la banda oscura: cuadro blanco con el glifo en morado Accenture (5,3:1 dentro del cuadro) y el
 * nombre en blanco (14:1 sobre #460073). Es el único fondo oscuro del portal: la marca va aquí, nunca sobre una cifra.
 */
function Brand() {
  return (
    <Link href={AREA} className="flex items-center gap-2.5" aria-label="Chargeability Monitor · inicio del área">
      <span aria-hidden="true" className="grid size-7 place-items-center rounded-md bg-on-accent-deep text-accent">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M2 12l3.5-4 3 2.5L14 4" />
          <path d="M10 4h4v4" />
        </svg>
      </span>
      <span className="leading-tight">
        <span className="block text-body font-semibold tracking-tight text-on-accent-deep">Chargeability Monitor</span>
        <span className="block text-caption text-on-accent-deep/70">Accenture · Iberia</span>
      </span>
    </Link>
  );
}

/** Period and cut live in the URL: this bar only edits it. The cut list is the one the engine actually holds. */
function Controls() {
  const { period, asOf, update } = useCut();
  const cuts = useApi<Cuts>("/api/cargable/cuts");
  const list = [...(cuts.data?.cuts ?? [])].reverse();
  const latest = list[0]?.as_of ?? null;
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Segmented<Period>
        label="Periodo"
        value={period}
        onChange={(v) => update({ period: v })}
        options={[
          { value: "PTD", label: "PTD", title: "Period to date: el periodo en curso, entre cortes" },
          { value: "QTD", label: "QTD", title: "Quarter to date: el trimestre acumulado" },
        ]}
      />
      <label className="flex items-center gap-2 text-caption text-on-accent-deep/80">
        Corte
        <select
          aria-label="Corte de datos"
          value={asOf ?? ""}
          onChange={(e) => update({ as_of: e.target.value || null })}
          disabled={list.length === 0}
          className="h-9 rounded-md border border-border bg-surface px-2 text-body text-ink"
        >
          <option value="">{latest ? `Último · ${longDate(latest)}` : "Último"}</option>
          {list.map((c) => (
            <option key={c.as_of} value={c.as_of}>
              {longDate(c.as_of)}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

/**
 * El armazón del área (ADR-0045, ADR-0047 y ADR-0049).
 *
 * Arriba, a lo ancho, la banda de marca: la vuelta al hub, el nombre del área y las dos cosas que valen para TODAS sus
 * pantallas —el periodo y el corte—. Debajo, a la izquierda, el cromo: primero lo que la página pone (su perímetro y
 * sus filtros) y después las secciones; a la derecha, la pantalla entera para las cifras.
 *
 * El orden del lateral no es casual: lo que se toca a cada paso —un filtro— queda arriba, a la altura de la vista, y
 * lo que se toca una vez —cambiar de sección— debajo. Y el periodo y el corte, que mandan sobre el área entera, se
 * van con la marca y dejan de parecer un filtro más.
 *
 * Por debajo de `lg` no hay espacio para una columna: el lateral se queda solo con las secciones, en una fila que se
 * desplaza y con la actual siempre a la vista, y el panel de la página se monta detrás del contenido.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { href } = useCut();
  const navRef = useRef<HTMLDivElement>(null);
  // On a phone the tab row scrolls: keep the current section in view (horizontally only, never moving the page)
  useEffect(() => {
    const nav = navRef.current;
    const current = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    const box = nav?.parentElement;
    if (current && box && box.scrollWidth > box.clientWidth) {
      box.scrollTo({ left: current.offsetLeft - box.clientWidth / 2 + current.offsetWidth / 2 });
    }
  }, [pathname]);
  return (
    <div className="min-h-screen">
      <a href="#contenido" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-pop">
        Saltar al contenido
      </a>
      {/* La banda de marca, a sangre y de lado a lado. Es pegajosa porque el corte que se está mirando tiene que estar
          a la vista en cualquier punto de una tabla larga. */}
      <header className="sticky top-0 z-30 bg-accent-deep">
        <div className="mx-auto flex max-w-[1480px] flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-3 md:px-6 lg:h-16 lg:flex-nowrap lg:py-0">
          <div className="flex items-center gap-4">
            <Link
              href="/"
              title="Volver a todas las áreas de RR. HH."
              className="inline-flex items-center gap-1.5 rounded-md border border-on-accent-deep/30 px-2.5 py-1.5 text-caption font-medium text-on-accent-deep/90 hover:border-on-accent-deep/60 hover:text-on-accent-deep"
            >
              <span aria-hidden="true">←</span> Todas las áreas
            </Link>
            <Brand />
          </div>
          <Controls />
        </div>
      </header>
      <div className="lg:flex lg:items-start">
        <aside
          aria-label="Navegación"
          className="border-b border-hairline bg-shell lg:sticky lg:top-16 lg:h-[calc(100vh-4rem)] lg:w-[17.5rem] lg:shrink-0 lg:overflow-y-auto lg:border-b-0 lg:border-r"
        >
          <ScrollX className="mx-auto max-w-[1280px] lg:max-w-none">
            <div ref={navRef} className="flex gap-1 px-4 py-2 lg:flex-col lg:gap-4 lg:px-3 lg:py-4">
              {NAV.map((grupo) => (
                <nav
                  key={grupo.titulo}
                  aria-label={grupo.titulo}
                  // En un móvil los dos bloques van en la MISMA fila que se desplaza (dos filas de pestañas comen
                  // demasiada altura), así que lo que los separa es una línea; desde `lg` la separa su rótulo.
                  className="flex gap-1 pl-2 [&:first-child]:border-l-0 [&:first-child]:pl-0 border-l border-hairline lg:flex-col lg:gap-0.5 lg:border-l-0 lg:pl-0"
                >
                  <p className="eyebrow hidden px-3 pb-1 lg:block">{grupo.titulo}</p>
                  {grupo.items.map((n) => {
                    const destino = areaPath(n.href);
                    const active = n.href === "/" ? pathname === AREA : pathname.startsWith(destino);
                    return (
                      <Link
                        key={n.href}
                        href={href(n.href)}
                        aria-current={active ? "page" : undefined}
                        className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2.5 text-body font-medium lg:mb-0 lg:rounded-md lg:border-b-0 lg:border-l-2 lg:py-1.5 ${
                          active
                            ? "border-accent text-ink lg:bg-accent-soft lg:font-semibold"
                            : "border-transparent text-muted hover:text-ink lg:hover:bg-sunken"
                        }`}
                      >
                        {n.label}
                      </Link>
                    );
                  })}
                </nav>
              ))}
            </div>
          </ScrollX>
          {/* Lo que aporta la página: su perímetro, sus filtros y sus cifras. Va DEBAJO de las secciones, no encima:
              el panel de Foco mide 1.113 px, así que con los filtros arriba había que bajar 1.129 px para cambiar de
              sección. Es el mismo error que ADR-0047 §7 corrigió en el móvil, y en el lateral se mide igual. Vacío en
              las pantallas que no lo usan, y también en un móvil, donde el panel se monta debajo del contenido. */}
          <div id={SIDE_PANEL_ID} className="empty:hidden px-4 pb-6 lg:px-5" />
        </aside>
        <div className="flex min-h-screen flex-1 flex-col lg:min-w-0">
          <main id="contenido" className="mx-auto w-full max-w-[1180px] flex-1 px-4 py-6 lg:px-8 lg:py-8">
            {children}
          </main>
          {/* En un móvil el lateral es cabecera, así que el panel de la página se monta AQUÍ, detrás de las cifras: en
              la cabecera dejaba ~1.200 px que atravesar antes de ver la primera. Desde `lg` este hueco se queda vacío
              y el panel vuelve a su columna (lo decide `SidePanel`, que es quien sabe el ancho). */}
          <aside
            id={SIDE_PANEL_MOBILE_ID}
            aria-label="Perímetro y filtros de la pantalla"
            className="mx-auto w-full max-w-[1180px] px-4 pb-6 empty:hidden lg:hidden"
          />
          <footer className="border-t border-hairline px-4 py-4 text-caption text-muted lg:px-8">
            <div className="mx-auto flex max-w-[1180px] flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
              <p>
                Datos locales: no salen de esta máquina. Todas las cifras las calcula el motor; los umbrales de alerta son provisionales.
              </p>
              <p className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <Link href={href("/mi-panel")} className="underline decoration-hairline underline-offset-4 hover:text-ink">
                  Mis vistas guardadas
                </Link>
                <span>
                  <Link href={href("/calidad")} className="underline decoration-hairline underline-offset-4 hover:text-ink">
                    Calidad de la carga
                  </Link>{" "}
                  <span className="text-faint">· comprobación técnica del fichero, no es una vista oficial</span>
                </span>
              </p>
            </div>
          </footer>
        </div>
      </div>
    </div>
  );
}
