"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { LevelProfile } from "@/components/charts/LevelProfile";
import { rowColumns } from "@/components/tables/rowColumns";
import { Async } from "@/components/ui/Async";
import { CategoryBar } from "@/components/ui/CategoryBar";
import { Tabs } from "@/components/ui/Controls";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { PeriodNote } from "@/components/ui/PeriodNote";
import { useCut } from "@/lib/cut";
import { isLadder, rowFilterHref, useFilters } from "@/lib/filters";
import { fte, hours, kusd, longDate, pct, pp, PERIOD_LABEL } from "@/lib/format";
import type { FocusRank, FocusRow, FocusView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const isTotal = (r: { label: string }) => r.label.startsWith("Total ");
const LEVEL_NAME: Record<string, string> = { l3: "Org Unit L3", l4: "Org Unit L4", l5: "Org Unit L5", l6: "Org Unit L6", l7: "Org Unit L7" };

/** A deficit in hours column: how many hours are missing against the target (not how many points). */
function deficitColumn(): Column<FocusRow> {
  return {
    key: "deficit",
    header: "Deficit (hours)",
    label: "Deficit in hours against the target",
    align: "right",
    render: (r) => <span className={r.deficit_h !== null && r.deficit_h < 0 ? "text-negative" : r.deficit_h !== null && r.deficit_h > 0 ? "text-positive" : "text-muted"}>{r.deficit_h === null ? "—" : hours(r.deficit_h).text}</span>,
    sort: (r) => r.deficit_h,
  };
}

/** Focus: one selection read the way a meeting reads it. The filters of the left column define the selection; the page says where its
 *  hours go, who is worst by which measure, how much the rows above target hide, and lets you go down a level without losing the filters. */
export function FocusPage() {
  const cut = useCut();
  const { values } = useFilters();
  const search = useSearchParams();
  const pathname = usePathname();
  const by = search.get("by") ?? "org";
  const state = useApi<FocusView>("/api/cargable/focus", { ...cut.query, ...values, by });
  return (
    <Async state={state}>
      {(d) => {
        const period = d.period;
        /** Where a click on a row goes: that row as a filter (an Org Unit, a level group or a country); other dimensions have no filter. */
        const rowHref = (kind: string, label: string): string | null => rowFilterHref(pathname, search, kind, label);
        /** The page where the hours of a category are (it keeps the filters, the period and the cut). */
        const hoursHref = (cat: string) => cut.href("/chargeability/hours", { cat });
        const link = (kind: string, label: string): ReactNode => {
          const href = rowHref(kind, label);
          return href ? (
            <Link href={href} title={`Filter by ${label}`} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
              {label}
            </Link>
          ) : (
            label
          );
        };
        const t = d.table;
        const tableColumns: Column<FocusRow>[] = rowColumns({
          firstHeader: t.kind === "org" ? "Org Unit" : (LEVEL_NAME[t.kind] ?? d.tabs.find((x) => x.key === t.kind)?.label ?? "Row"),
          period,
          first: (r) =>
            t.leaf && r.label === t.selected ? (
              <span className="font-semibold text-accent">
                {r.label} <span className="text-caption font-normal text-muted">(selected)</span>
              </span>
            ) : isTotal(r) ? (
              <span className="font-semibold">{r.label}</span>
            ) : (
              link(t.kind, r.label)
            ),
        });
        tableColumns.splice(5, 0, deficitColumn());
        const levelColumns: Column<FocusRow>[] = rowColumns({
          firstHeader: "Management Level Group",
          period,
          first: (r) => (isTotal(r) ? <span className="font-semibold">{r.label}</span> : link("level", r.label)),
        });
        levelColumns.splice(5, 0, deficitColumn());
        const label = d.label === "Iberia" ? "Total Iberia" : d.label;
        const gn = d.gross_net;
        return (
          <>
            <PageHeader
              title={label}
              subtitle={`Focus · ${PERIOD_LABEL[period]} · cut of ${longDate(d.as_of)}. Choose a unit, go down to the level and the detail without losing the filters.`}
              actions={<SheetLinks />}
            />
            <PeriodNote basis={d.period_basis} />

            <Section title="Where the hours go" flush>
              <div className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
                <p className="mb-3 max-w-[80ch] text-body text-muted">
                  The non-chargeable time of this selection over its available hours. Two units with the same gap can need opposite decisions.
                </p>
                {d.hours.categories ? <CategoryBar categories={d.hours.categories} hrefFor={hoursHref} /> : null}
                <dl className="mt-4 grid gap-4 sm:grid-cols-2">
                  <Fact
                    label="Unassigned capacity"
                    value={d.hours.unassigned_fte === null ? "—" : `${fte(d.hours.unassigned_fte).text} FTE`}
                    note="people-equivalent of the S&U hours"
                    href={hoursHref("S&U")}
                  />
                  <Fact
                    label="Absence"
                    value={d.hours.absence_share === null ? "—" : pct(d.hours.absence_share).text}
                    note="of the available hours, outside the base of chargeability"
                    href={hoursHref("Absence")}
                  />
                </dl>
                <p className="mt-3 text-caption text-muted">Click a category, or any figure above, to see where those hours are: by unit, level, country, job family and industry, and what they have been doing cut by cut.</p>
              </div>
            </Section>

            <Section title="Who is worst, by which measure">
              <p className="mb-4 max-w-[80ch] text-body text-muted">
                The three measures do not coincide. A big gap in points over few people moves few hours; choosing one measure or another changes who is reviewed first.
              </p>
              <div className="grid gap-4 md:grid-cols-3">
                <Ranking title="Net deficit in hours" items={d.rankings.deficit_h} show={(v) => hours(v).text} link={(l) => link(t.kind, l)} />
                <Ranking title="Gap in percentage points" items={d.rankings.gap_pp} show={(v) => pp(v).text} link={(l) => link(t.kind, l)} />
                <Ranking title="Monetized variance" items={d.rankings.mon_var_kusd} show={(v) => kusd(v).text} link={(l) => link(t.kind, l)} />
              </div>
              <p className="mt-2 text-caption text-muted">Rows by {t.title.split(" of ")[0]}; each is compared with its own effective target.</p>
            </Section>

            {gn.n_below + gn.n_above > 0 ? (
              <Section title="Gross and net deficit">
                <div className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
                  <p className="max-w-[80ch] text-body text-ink">
                    The {gn.n_below} rows below target add up to {hours(gn.below_h).text}, and the {gn.n_above} above it contribute {hours(gn.above_h).text}: a net of{" "}
                    <strong>{hours(gn.net_h).text}</strong>.
                    {gn.hidden_share !== null ? ` The compensation covers ${pct(gn.hidden_share).text} of the shortfall inside.` : ""}
                  </p>
                  <p className="mt-2 max-w-[80ch] text-caption text-muted">
                    The net is the figure that is published and the right one to know how the selection is doing; the gross says how many teams to go and see. The sum of the rows
                    need not match the deficit of the selection: each row is compared with ITS effective target, and the official one exists only for Iberia and for an unfiltered
                    service.
                  </p>
                </div>
              </Section>
            ) : null}

            <Section title={`${t.title} · ${PERIOD_LABEL[period]}`}>
              <Tabs
                label="Break the selection down by"
                items={d.tabs.map((x) => ({ href: cut.href("/chargeability/focus", { by: x.key === "org" ? null : x.key }), label: x.label, active: x.key === by }))}
              />
              {t.leaf ? (
                <p className="mb-3 text-body text-muted">
                  {t.selected} has no {LEVEL_NAME[t.below ?? "l7"]} below it: its {fte(d.headline.fte).text} people are assigned to it directly. The table shows it (highlighted) among the
                  other {LEVEL_NAME[t.kind]} of the same parent; click one to filter by it.
                </p>
              ) : null}
              <DataTable
                caption={t.title}
                rows={t.rows}
                total={t.total}
                rowKey={(r) => r.label}
                /* un escalafón llega por senioridad y no se reordena; el resto arranca por tamaño (ADR-0045) */
                initialSort={isLadder(t.kind) ? undefined : { key: "fte", dir: "desc" }}
                columns={tableColumns}
                minWidth="min-w-[860px]"
              />
              <p className="mt-2 text-caption text-muted">
                The rows add up to the selection. The deficit in hours is charged hours minus target x available hours: it measures how many hours are missing, not how many points. As soon as
                any filter is applied there is no official target for that cut, so the dynamic one (~, an estimate) is used.
              </p>
            </Section>

            <Section title={`Management Level Group of ${label}`}>
              <p className="mb-4 max-w-[80ch] text-body text-muted">
                The same selection split by level: a service can do well overall and have a whole level below target. Click a level to filter by it without losing the unit.
              </p>
              <LevelProfile rows={d.levels.rows} hrefFor={(l) => rowHref("level", l)} linkTitle={(l) => `Filter by ${l}`} />
              <DataTable
                caption="Management Level Group"
                rows={d.levels.rows}
                total={d.levels.total}
                rowKey={(r) => r.label}
                /* escalafón: llega ordenado por senioridad y la tabla no lo reordena (ADR-0045) */
                columns={levelColumns}
                minWidth="min-w-[860px]"
              />
            </Section>
          </>
        );
      }}
    </Async>
  );
}

/** Links to the other sheets that keep the selection (the filters, the period and the cut travel with every link). */
function SheetLinks() {
  const cut = useCut();
  const items = [
    { href: cut.href("/chargeability"), label: "Summary" },
    { href: cut.href("/chargeability/analysis"), label: "Analysis" },
  ];
  return (
    <nav aria-label="Other sheets with this selection" className="flex flex-wrap gap-2">
      {items.map((i) => (
        <Link key={i.label} href={i.href} className="inline-flex h-9 items-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken">
          {i.label} →
        </Link>
      ))}
    </nav>
  );
}

function Fact({ label, value, note, href }: { label: string; value: string; note: string; href: string }) {
  return (
    <div>
      <dt className="eyebrow">
        <Link href={href} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
          {label}
        </Link>
      </dt>
      <dd className="mt-1">
        <Link href={href} title="See where these hours are" className="num text-title font-semibold text-ink underline decoration-hairline underline-offset-4 hover:decoration-ink">
          {value}
        </Link>
        <span className="ml-2 text-caption text-muted">{note}</span>
      </dd>
    </div>
  );
}

function Ranking({ title, items, show, link }: { title: string; items: FocusRank[]; show: (v: number) => string; link: (label: string) => ReactNode }) {
  return (
    <article aria-label={title} className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
      <h3 className="eyebrow">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-2 text-body text-muted">No rows to rank.</p>
      ) : (
        <ol className="mt-3 space-y-1.5 text-body">
          {items.map((x, i) => (
            <li key={x.label} className="flex items-baseline justify-between gap-3">
              <span className={i === 0 ? "font-semibold text-ink" : "text-ink"}>
                {i + 1}. {link(x.label)}
              </span>
              <span className="num shrink-0 text-muted">{show(x.value)}</span>
            </li>
          ))}
        </ol>
      )}
    </article>
  );
}

