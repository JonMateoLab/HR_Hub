"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { ModuleGlyph } from "@/components/hub/icons";
import { ScrollX } from "@/components/ui/ScrollX";
import { Wordmark } from "@/components/shell/Wordmark";
import { useCut } from "@/lib/cut";
import type { ModuleIcon } from "@/lib/modules";

export interface NavItem {
  href: string;
  label: string;
  /** Other routes that belong to this section (it stays marked while you are on them). */
  also?: readonly string[];
}

/**
 * The frame every HR area shares: the house, the area's name, «← All areas», its own controls, the section links and a footer.
 * Each area passes its own tabs and (optionally) the controls that belong to it; the look is the same everywhere.
 * `keepCut` makes the tabs carry the period and cut of the URL (Chargeability); other areas leave the URL alone.
 *
 * `layout="side"` has NO top bar: the house, the area and the way back ride at the top of the LEFT column, which is sticky, so
 * every view says which hub is being read even half way down the page (ADR-0055); under them go the `filters`, the section links
 * and the link to the methodology. On a phone that column is a block above the content: links as a row of tabs, filters under
 * them. `layout="top"` is the classic row of tabs under a header bar.
 */

export function AreaShell({
  name,
  sub,
  icon,
  base,
  nav,
  controls,
  footer,
  keepCut = false,
  carry,
  layout = "top",
  filters,
  children,
}: {
  name: string;
  sub: string;
  icon: ModuleIcon;
  base: string;
  nav: readonly NavItem[];
  controls?: ReactNode;
  footer: string;
  keepCut?: boolean;
  /** URL parameters the section links carry from page to page (an area with its own filters, like HC Plan). */
  carry?: readonly string[];
  layout?: "top" | "side";
  /** Side layout only: what goes at the top of the left column, above the section links. */
  filters?: ReactNode;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const { href } = useCut();
  const search = useSearchParams();
  /** A section link: with `keepCut` it carries the period, the cut and the Chargeability filters; with `carry` the area's own. */
  const linkTo = (path: string) => {
    if (keepCut) return href(path);
    if (!carry) return path;
    const p = new URLSearchParams();
    for (const k of carry) {
      const v = search.get(k);
      if (v) p.set(k, v);
    }
    const q = p.toString();
    return q ? `${path}?${q}` : path;
  };
  const navRef = useRef<HTMLElement>(null);
  // On a phone the tab row scrolls: keep the current section in view (horizontally only, never moving the page)
  useEffect(() => {
    const el = navRef.current;
    const current = el?.querySelector<HTMLElement>('[aria-current="page"]');
    const box = el?.parentElement;
    if (current && box) box.scrollTo({ left: current.offsetLeft - box.clientWidth / 2 + current.offsetWidth / 2 });
  }, [pathname]);
  const side = layout === "side";
  const wide = side ? "max-w-[1480px]" : "max-w-[1280px]";
  const allAreas = (className: string) => (
    <Link href="/" className={className} title="Back to all HR areas">
      <span aria-hidden="true">←</span> All areas
    </Link>
  );
  const methodology = (
    <Link
      href={`/methodology#${base.replace(/^\//, "")}`}
      className="text-caption text-muted underline-offset-2 hover:text-ink hover:underline"
      title="How the figures of this area are defined and the quality of its data"
    >
      Methodology &amp; data quality
    </Link>
  );
  /** Which area you are in: its mark, its name and what it covers. One block, so it reads the same wherever it is placed. */
  const identity = (
    <Link href={base} className="flex items-center gap-2.5" aria-label={`${name} · home`}>
      <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-md bg-accent text-on-accent">
        <ModuleGlyph name={icon} className="size-4" />
      </span>
      <span className="min-w-0 leading-tight">
        <span className="block text-body font-semibold tracking-tight text-ink">{name}</span>
        <span className="block text-caption text-muted">{sub}</span>
      </span>
    </Link>
  );
  /** The house and the area, stacked for the left column: the signature on top, the area under it and the way back to the hub. */
  const brand = (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <Link href="/" title="Back to all HR areas">
          <Wordmark />
        </Link>
        {allAreas("inline-flex shrink-0 items-center gap-1 text-caption font-medium text-muted hover:text-ink")}
      </div>
      {identity}
    </div>
  );
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#contenido" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-pop">
        Skip to content
      </a>
      {side ? null : (
        <header className="border-b border-hairline bg-surface">
          <div className={`mx-auto flex ${wide} flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-3 md:px-6`}>
            <div className="flex items-center gap-4">
              <Link href="/" title="Back to all HR areas" className="hidden lg:block">
                <Wordmark />
              </Link>
              {allAreas("inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-caption font-medium text-muted hover:border-accent/40 hover:text-ink")}
              {identity}
            </div>
            <div className="flex items-center gap-4">
              {controls}
              {methodology}
            </div>
          </div>
          <ScrollX className="mx-auto max-w-[1280px]">
            <nav ref={navRef} aria-label="Sections" className="flex gap-1 px-4 md:px-6">
              {nav.map((n) => (
                <NavLink key={n.href} item={n} to={linkTo(n.href)} base={base} pathname={pathname} />
              ))}
            </nav>
          </ScrollX>
        </header>
      )}
      {side ? (
        <div className={`mx-auto flex w-full ${wide} flex-1 flex-col lg:flex-row`}>
          <aside
            aria-label="Area, filters and sections"
            className="flex flex-col border-b border-hairline bg-surface lg:sticky lg:top-0 lg:max-h-screen lg:w-[15rem] lg:shrink-0 lg:self-start lg:overflow-y-auto lg:border-b-0 lg:border-r"
          >
            {/* la casa y el area van arriba del todo y viajan con el scroll: en cualquier vista se ve que hub se esta leyendo */}
            <div className="border-b border-hairline px-4 py-3.5 lg:px-5 lg:py-4">
              {brand}
              {controls ? <div className="mt-3">{controls}</div> : null}
            </div>
            {filters ? <div className="order-2 border-t border-hairline px-4 py-4 lg:order-1 lg:border-t-0 lg:border-b lg:px-5 lg:py-5">{filters}</div> : null}
            <ScrollX className="order-1 lg:order-2">
              <nav ref={navRef} aria-label="Sections" className="flex gap-1 px-4 lg:flex-col lg:gap-0.5 lg:px-3 lg:py-4">
                <p className="eyebrow hidden px-3 pb-1 lg:block">Sections</p>
                {nav.map((n) => (
                  <NavLink key={n.href} item={n} to={linkTo(n.href)} base={base} pathname={pathname} side />
                ))}
              </nav>
            </ScrollX>
            <div className="order-3 border-t border-hairline px-4 py-3 lg:px-5 lg:py-4">{methodology}</div>
          </aside>
          <main id="contenido" className="min-w-0 flex-1 px-4 py-6 md:px-6 lg:px-8">
            {children}
          </main>
        </div>
      ) : (
        <main id="contenido" className="mx-auto w-full max-w-[1280px] flex-1 px-4 py-6 md:px-6">
          {children}
        </main>
      )}
      <footer className="border-t border-hairline px-4 py-4 text-caption text-muted md:px-6">
        <p className={`mx-auto ${wide}`}>{footer}</p>
        <p className={`mx-auto ${wide} mt-1 text-faint`}>Accenture internal use only.</p>
      </footer>
    </div>
  );
}

function NavLink({ item, to, base, pathname, side = false }: { item: NavItem; to: string; base: string; pathname: string; side?: boolean }) {
  const active = (item.href === base ? pathname === base : pathname.startsWith(item.href)) || !!item.also?.some((p) => pathname.startsWith(p));
  // in the side column the active link is a tinted block with an accent bar on its left; as a phone tab it is underlined
  const cls = side
    ? `-mb-px whitespace-nowrap border-b-2 px-3 py-2.5 text-body font-medium lg:mb-0 lg:rounded-md lg:border-b-0 lg:border-l-2 lg:py-1.5 ${
        active ? "border-accent text-ink lg:bg-accent-soft lg:font-semibold" : "border-transparent text-muted hover:text-ink lg:hover:bg-sunken"
      }`
    : `-mb-px whitespace-nowrap border-b-2 px-3 py-2.5 text-body font-medium ${active ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink"}`;
  return (
    <Link href={to} aria-current={active ? "page" : undefined} className={cls}>
      {item.label}
    </Link>
  );
}
