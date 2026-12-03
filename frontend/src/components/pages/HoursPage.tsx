"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { EvolutionChart } from "@/components/charts/EvolutionChart";
import { Async } from "@/components/ui/Async";
import { COLORS } from "@/components/ui/CategoryBar";
import { ScrollX } from "@/components/ui/ScrollX";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { PeriodNote } from "@/components/ui/PeriodNote";
import { useCut } from "@/lib/cut";
import { rowFilterHref, useFilters } from "@/lib/filters";
import { fte, hours, longDate, pct, PERIOD_LABEL, shortDate } from "@/lib/format";
import type { HoursCat, HoursRow, HoursView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const CATS: HoursCat[] = ["BD", "MD&I", "M&O", "S&U", "PD&R", "Absence"];
const isCat = (v: string | null): v is HoursCat => CATS.includes(v as HoursCat);
// the lines are SVG: hex twins of the category colours (tokens --rgb-cat-*)
const HEX: Record<HoursCat, string> = { BD: "#2E2166", "MD&I": "#7C6BC9", "M&O": "#9A8CD6", "S&U": "#71717A", "PD&R": "#A8A8B3", Absence: "#CFC7EC" };
const TEAL = "rgb(var(--rgb-cat-mdi))"; // the weight bars: how much of a row's own available hours go to the category

/**
 * Hours: where the hours of ONE non-chargeable category are, opened from «Where the hours go» in Focus. Per row two figures that
 * answer two questions: where the volume is (hours and share of the selection's) and how much it weighs inside each row's own
 * available hours. Same filters as every sheet; a row becomes a filter when it can.
 */
export function HoursPage() {
  const cut = useCut();
  const { values } = useFilters();
  const search = useSearchParams();
  const pathname = usePathname();
  const raw = search.get("cat");
  const cat: HoursCat = isCat(raw) ? raw : "S&U";
  const state = useApi<HoursView>("/api/cargable/hours", { ...cut.query, ...values, cat });
  return (
    <Async state={state}>
      {(d) => {
        const link = (kind: string, label: string): ReactNode => {
          const href = rowFilterHref(pathname, search, kind, label);
          return href ? (
            <Link href={href} title={`Filter by ${label}`} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
              {label}
            </Link>
          ) : (
            label
          );
        };
        const label = d.label === "Iberia" ? "Total Iberia" : d.label;
        const color = COLORS[cat] ?? "rgb(var(--rgb-faint))";
        const known = d.trend.filter((t) => t.share !== null);
        const first = known[0];
        const last = known[known.length - 1];
        return (
          <>
            <PageHeader
              title={d.category.name}
              subtitle={`Where those hours are in ${label} · ${PERIOD_LABEL[d.period]} · cut of ${longDate(d.as_of)}. Two figures per row: where the volume is and how much it weighs inside each one's own available hours. They are not the same question.`}
              actions={
                <Link href={cut.href("/chargeability/focus")} className="inline-flex h-9 items-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken">
                  ← Focus
                </Link>
              }
            />
            <PeriodNote basis={d.period_basis} />

            <nav aria-label="Category" className="mb-6 flex flex-wrap items-center gap-2">
              <span className="eyebrow mr-1">Category</span>
              {d.categories.map((c) => {
                const on = c.key === cat;
                return (
                  <Link
                    key={c.key}
                    href={cut.href("/chargeability/hours", { cat: c.key })}
                    aria-current={on ? "page" : undefined}
                    title={c.name}
                    className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-body ${on ? "border-ink/40 bg-surface font-semibold text-ink" : "border-hairline bg-canvas text-muted hover:text-ink"}`}
                  >
                    <span aria-hidden="true" className="inline-block size-2 rounded-sm" style={{ background: COLORS[c.key] }} />
                    {c.key}
                  </Link>
                );
              })}
            </nav>

            <div className="mb-2 grid gap-4 sm:grid-cols-2">
              <div className="rounded-2xl border border-hairline bg-surface px-5 py-4 shadow-card">
                <p className="eyebrow">Hours</p>
                <p className="num mt-2 text-title font-semibold text-ink">{hours(d.hours).text}</p>
                <p className="mt-1 text-caption text-muted">{d.share === null ? "—" : `${pct(d.share).text} of the available hours`}</p>
              </div>
              <div className="rounded-2xl border border-hairline bg-surface px-5 py-4 shadow-card">
                <p className="eyebrow">Perimeter</p>
                <p className="mt-2 text-title font-semibold text-ink">{label}</p>
                <p className="mt-1 text-caption text-muted">{fte(d.fte).text} FTE</p>
              </div>
            </div>

            <Section title="What they have been doing">
              <EvolutionChart
                title={`${d.category.name} of ${label}, as a share of the available hours, by cut`}
                data={d.trend.map((t) => ({ as_of: t.as_of, share: t.share }))}
                series={[{ key: "share", label: `${cat} · ${label}`, color: HEX[cat] }]}
                height={240}
              />
              {first && last && first.share !== null && last.share !== null ? (
                <p className="mt-2 text-caption text-muted">
                  From {shortDate(first.as_of)} to {shortDate(last.as_of)}: {pct(first.share).text} → {pct(last.share).text} of the available hours ({hours(first.hours).text} →{" "}
                  {hours(last.hours).text}). Each point is a published cut; a cut where the selection did not exist does not appear.
                </p>
              ) : null}
            </Section>

            {d.tables.map((t) => (
              <Section key={t.key} title={t.title}>
                <HoursTable title={t.title} kind={t.kind} rows={t.rows} color={color} link={link} />
              </Section>
            ))}
            <p className="mt-6 text-caption text-muted">
              Where the volume is: the hours of the category in the row and their share of the selection&apos;s. Weight: those hours over the row&apos;s own available hours.
              {cat === "Absence" ? " Absence sits outside the base of available hours; it is shown against it all the same." : ""}
            </p>
          </>
        );
      }}
    </Async>
  );
}

function HoursTable({ title, kind, rows, color, link }: { title: string; kind: string; rows: HoursRow[]; color: string; link: (kind: string, label: string) => ReactNode }) {
  const shown = rows.filter((r) => r.hours > 0 || (r.weight ?? 0) > 0);
  if (shown.length === 0) return <p className="rounded-2xl border border-dashed border-border bg-surface px-6 py-5 text-body text-muted">No hours in this category here.</p>;
  const maxShare = Math.max(...shown.map((r) => r.share ?? 0), 0.0001);
  const maxWeight = Math.max(...shown.map((r) => r.weight ?? 0), 0.0001);
  return (
    <figure className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <ScrollX>
        <table className="w-full min-w-[640px] border-collapse text-caption">
          <caption className="sr-only">{title}: hours of the category, share of the selection and weight on each row&apos;s own available hours</caption>
          <thead>
            <tr className="text-left text-muted">
              <th scope="col" className="pb-2 pr-3 font-medium">{title}</th>
              <th scope="col" className="pb-2 pr-3 font-medium">Where the volume is</th>
              <th scope="col" className="pb-2 font-medium">Weight on its own available hours</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.label} className="border-t border-hairline/70">
                <th scope="row" className="py-2 pr-3 text-left font-medium text-ink">
                  {link(kind, r.label)}
                  <span className="num ml-2 font-normal text-muted">{fte(r.fte).text} FTE</span>
                </th>
                <td className="py-2 pr-3">
                  <div className="flex items-center gap-2">
                    <div aria-hidden="true" className="h-2.5 w-full min-w-[4rem] rounded-sm bg-sunken">
                      <div className="h-2.5 rounded-sm" style={{ width: `${((r.share ?? 0) / maxShare) * 100}%`, background: color }} title={`${hours(r.hours).text} · ${pct(r.share).text} of the total`} />
                    </div>
                    <span className="num w-32 shrink-0 whitespace-nowrap text-right text-ink">
                      {hours(r.hours).text} <span className="text-muted">({pct(r.share).text})</span>
                    </span>
                  </div>
                </td>
                <td className="py-2">
                  <div className="flex items-center gap-2">
                    <div aria-hidden="true" className="h-2.5 w-full min-w-[4rem] rounded-sm bg-sunken">
                      <div className="h-2.5 rounded-sm" style={{ width: `${((r.weight ?? 0) / maxWeight) * 100}%`, background: TEAL }} title={`${pct(r.weight).text} of its available hours`} />
                    </div>
                    <span className="num w-14 shrink-0 text-right text-ink">{pct(r.weight).text}</span>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollX>
    </figure>
  );
}
