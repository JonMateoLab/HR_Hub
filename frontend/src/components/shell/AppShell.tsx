"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { useCut } from "@/lib/cut";
import { longDate } from "@/lib/format";
import type { Cuts, Period } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { Segmented } from "@/components/ui/Controls";
import { ScrollX } from "@/components/ui/ScrollX";

const NAV = [
  { href: "/", label: "Resumen" },
  { href: "/foco", label: "Foco" },
  { href: "/explorar", label: "Explorar" },
  { href: "/evolucion", label: "Evolución" },
  { href: "/alertas", label: "Alertas" },
  { href: "/calidad", label: "Calidad" },
  { href: "/ask", label: "Consulta" },
  { href: "/mi-panel", label: "Mi panel" },
  { href: "/cargar", label: "Cargar" },
] as const;

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2.5" aria-label="Chargeability Monitor · inicio">
      <span aria-hidden="true" className="grid size-7 place-items-center rounded-md bg-accent text-on-accent">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M2 12l3.5-4 3 2.5L14 4" />
          <path d="M10 4h4v4" />
        </svg>
      </span>
      <span className="leading-tight">
        <span className="block text-body font-semibold tracking-tight text-ink">Chargeability Monitor</span>
        <span className="block text-caption text-muted">Iberia</span>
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
      <label className="flex items-center gap-2 text-caption text-muted">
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

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { href } = useCut();
  const navRef = useRef<HTMLElement>(null);
  // On a phone the tab row scrolls: keep the current section in view (horizontally only, never moving the page)
  useEffect(() => {
    const nav = navRef.current;
    const current = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    const box = nav?.parentElement;
    if (current && box) box.scrollTo({ left: current.offsetLeft - box.clientWidth / 2 + current.offsetWidth / 2 });
  }, [pathname]);
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#contenido" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-pop">
        Saltar al contenido
      </a>
      <header className="border-b border-hairline bg-surface">
        <div className="mx-auto flex max-w-[1280px] flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-3 md:px-6">
          <Brand />
          <Controls />
        </div>
        <ScrollX className="mx-auto max-w-[1280px]">
        <nav ref={navRef} aria-label="Secciones" className="flex gap-1 px-4 md:px-6">
          {NAV.map((n) => {
            const active = n.href === "/" ? pathname === "/" : pathname.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={href(n.href)}
                aria-current={active ? "page" : undefined}
                className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2.5 text-body font-medium ${
                  active ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink"
                }`}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>
        </ScrollX>
      </header>
      <main id="contenido" className="mx-auto w-full max-w-[1280px] flex-1 px-4 py-6 md:px-6">
        {children}
      </main>
      <footer className="border-t border-hairline px-4 py-4 text-caption text-muted md:px-6">
        <p className="mx-auto max-w-[1280px]">
          Datos locales: no salen de esta máquina. Todas las cifras las calcula el motor; los umbrales de alerta son provisionales.
        </p>
      </footer>
    </div>
  );
}
