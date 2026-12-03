"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { TrendChart } from "@/components/charts/TrendChart";
import { LevelProfile } from "@/components/charts/LevelProfile";
import { rowColumns } from "@/components/tables/rowColumns";
import { CategoryBar } from "@/components/ui/CategoryBar";
import { EmptyState } from "@/components/ui/Controls";
import { DataTable } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { ErrorState } from "@/components/ui/ErrorState";
import { KpiHero, KpiTile, Line } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useCut } from "@/lib/cut";
import { filterHref, useFilters, type OrgKey } from "@/lib/filters";
import { fte, kusd, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { Period, ReportView, Row } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const isTotal = (r: Row) => r.label.startsWith("Total ");

const LEVEL_NAME: Record<"l3" | "l4" | "l5" | "l6" | "l7", string> = { l3: "Org Unit L3", l4: "Org Unit L4", l5: "Org Unit L5", l6: "Org Unit L6", l7: "Org Unit L7" };

/** The home page: the executive summary of the monthly e-mail, for all Iberia or for one country / Org Unit L3. */
export function ReportPage() {
  const cut = useCut();
  const search = useSearchParams();
  const pathname = usePathname();
  const { values } = useFilters(); // the filters live in the left column of the shell: every sheet reads the same selection
  const { country } = values;
  const org: Record<OrgKey, string | null> = { l3: values.l3, l4: values.l4, l5: values.l5, l6: values.l6 };
  const state = useApi<ReportView>("/api/cargable/report", { ...cut.query, ...values });

  // keep the last good answer on screen while a new one loads, so the filters never disappear under the user's hand
  const [kept, setKept] = useState<ReportView | null>(null);
  useEffect(() => {
    if (state.data) setKept(state.data);
  }, [state.data]);
  const data = state.data ?? kept;
  const busy = state.loading && data !== null;

  /** URL of this page with one filter changed (and the period, the cut and the other filters kept). */
  const withFilter = (key: "country" | "level" | OrgKey, value: string | null, keepDeeper = false) => filterHref(pathname, search, key, value, keepDeeper);
  const deepest = (["l6", "l5", "l4", "l3"] as const).find((k) => org[k]) ?? null;

  if (state.error && state.error.status !== 404) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (data === null && !state.error) return <PageSkeleton />;

  const noData = state.error?.status === 404;
  const period = cut.period;

  return (
    <div aria-busy={busy} className={busy ? "opacity-70 transition-opacity" : "transition-opacity"}>
      <PageHeader
        title="Iberia summary"
        subtitle={
          data
            ? `Cut of ${longDate(data.as_of)} · ${PERIOD_LABEL[period]} · ${noData ? "no data" : data.label}. Chargeability recalculated from the hours; the variance against target follows the official report's convention.`
            : undefined
        }
      />

      {noData || !data ? (
        <EmptyState
          title="No data for this combination of filters"
          hint="That country has no people in that service in the chosen cut. Change one of the filters or clear them."
        />
      ) : (
        <>
          <Headline data={data} period={period} />

          <Section title={`Non-chargeable time (${period}) · ${data.label}`}>
            <div className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
              <CategoryBar categories={data.headline[period].categories} scaleMax={0.2} />
            </div>
          </Section>

          <Section title="Conclusions">
            <ul className="space-y-3" data-testid="report-summary">
              {data.summary.map((s) => (
                <li key={s.kind} className="rounded-2xl border border-hairline bg-surface px-5 py-4 shadow-card">
                  <p className="eyebrow">{s.title}</p>
                  <p className="mt-1 max-w-[80ch] text-body text-ink">{s.text}</p>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-caption text-muted">
              Automatic summary: it only restates the figures in the tables. Rows with fewer than 10 FTE are not highlighted.
            </p>
          </Section>

          <Section title={`${data.main.title} · ${PERIOD_LABEL[period]}`}>
            {data.main.leaf ? (
              <p className="mb-3 text-body text-muted">
                {data.main.selected} has no {LEVEL_NAME[data.main.below as keyof typeof LEVEL_NAME]} below it: its {fte(data.headline[period].fte).text} people are assigned to it directly. The table
                shows it (highlighted) among the other {LEVEL_NAME[data.main.kind]} of the same parent; click one to filter by it.
              </p>
            ) : deepest && data.main.kind === "l3" ? (
              <p className="mb-3 text-body text-muted">Services (Org Unit L3) that contain {org.l4}. Click one to see {org.l4} inside that service.</p>
            ) : deepest ? (
              <p className="mb-3 text-body text-muted">
                {LEVEL_NAME[data.main.kind]} within {data.label.split(" · ")[0]}. The direct row is the people assigned to {org[deepest]} itself. Click a row to filter by it.
              </p>
            ) : null}
            <DataTable
              caption={data.main.title}
              rows={data.main.rows}
              total={data.main.total}
              rowKey={(r) => r.label}
              initialSort={{ key: "fte", dir: "desc" }}
              columns={rowColumns({
                firstHeader: data.main.kind === "l3" ? "Service (Org Unit L3)" : LEVEL_NAME[data.main.kind],
                period,
                first: (r) =>
                  data.main.leaf && r.label === data.main.selected ? (
                    <span className="font-semibold text-accent">
                      {r.label} <span className="text-caption font-normal text-muted">(selected)</span>
                    </span>
                  ) : isTotal(r) || r.label.startsWith("(") || data.main.kind === "l7" ? (
                    <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>
                  ) : (
                    // a row filters by its own level; the services of an L4 chosen on its own keep that L4
                    <FilterLink href={withFilter(data.main.kind as OrgKey, r.label, data.main.kind === "l3")} title={`Filter by ${r.label}`}>
                      {r.label}
                    </FilterLink>
                  ),
              })}
            />
          </Section>

          <Section title={`Management Level Group · ${PERIOD_LABEL[period]}`}>
            <LevelProfile rows={data.levels.rows} />
            <DataTable
              caption="Level group"
              rows={data.levels.rows}
              total={data.levels.total}
              rowKey={(r) => r.label}
              /* escalafón: llega ordenado por senioridad y la tabla no lo reordena (ADR-0045) */
              columns={rowColumns({
                firstHeader: "Management Level Group",
                period,
                first: (r) => <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>,
              })}
            />
          </Section>

          <Section title={`${data.countries.title} · ${PERIOD_LABEL[period]}`}>
            {country ? <p className="mb-3 text-body text-muted">All countries of the selection; filtered by {country}.</p> : null}
            <DataTable
              caption="Country"
              rows={data.countries.rows}
              total={data.countries.total}
              rowKey={(r) => r.label}
              initialSort={{ key: "fte", dir: "desc" }}
              columns={rowColumns({
                firstHeader: "Country",
                period,
                first: (r) =>
                  isTotal(r) || r.label.startsWith("(") ? (
                    <span className={isTotal(r) ? "font-semibold" : undefined}>{r.label}</span>
                  ) : (
                    <FilterLink href={withFilter("country", r.label)} title={`Filter by ${r.label}`}>
                      {r.label}
                    </FilterLink>
                  ),
              })}
            />
          </Section>

          <Section title="Trend by cut">
            <TrendChart points={data.trend.points} title={`Chargeability ${period} and non-chargeable time of ${data.label} by cut`} />
            {data.trend.points.some((p) => p.goal_source === "dynamic") ? (
              <p className="mt-2 text-caption text-muted">The target for this selection is the dynamic one, an estimate (~): there is no official target for this cut of the data.</p>
            ) : null}
          </Section>
        </>
      )}
    </div>
  );
}

function FilterLink({ href, title, children }: { href: string; title: string; children: ReactNode }) {
  return (
    <Link href={href} title={title} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
      {children}
    </Link>
  );
}

function Headline({ data, period }: { data: ReportView; period: Period }) {
  const ptd = data.headline.PTD;
  const qtd = data.headline.QTD;
  const head = data.headline[period];
  const split = data.filters.country ? null : data.countries.rows.filter((r) => (r.fte_share ?? 0) >= 0.0005 && !r.label.startsWith("("));
  // the country table follows the chosen period: the other period's rows come from the same report asked for that period
  const cut = useCut();
  const { values } = useFilters();
  const otherPeriod: Period = period === "PTD" ? "QTD" : "PTD";
  const other = useApi<ReportView>("/api/cargable/report", { ...cut.query, ...values, period: otherPeriod });
  const countryRows = (p: Period): Row[] | null => {
    const rows = p === period ? data.countries.rows : other.data?.countries.rows;
    return rows ? rows.filter((r) => !isTotal(r) && !r.label.startsWith("(") && (r.fte_share ?? 0) >= 0.0005) : null;
  };
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <HeroFor row={ptd} period="PTD" active={period === "PTD"} countries={countryRows("PTD")} />
      <HeroFor row={qtd} period="QTD" active={period === "QTD"} countries={countryRows("QTD")} />
      <KpiTile
        label="FTE"
        value={fte(head.fte).text}
        sub={split && split.length > 1 ? split.map((r) => `${r.label} ${pct(r.fte_share).text}`).join(" · ") : "headcount of the cut"}
      />
      <KpiTile
        label="Monetized variance PTD"
        value={kusd(ptd.mon_var_kusd).text}
        tone={ptd.mon_var_kusd !== null && ptd.mon_var_kusd < 0 ? "negative" : "positive"}
        sub={<>QTD cumulative: {kusd(qtd.mon_var_kusd).text}</>}
      />
    </div>
  );
}

function HeroFor({ row, period, active, countries }: { row: Row; period: Period; active: boolean; countries: Row[] | null }) {
  return (
    <div className={active ? "rounded-2xl ring-2 ring-accent/40" : undefined}>
      <KpiHero label={`Chargeability ${period}`} value={pct(row.chg).text} aside={<GoalBadge source={row.goal_source} />}>
        <Line label="Target">{pct(row.goal).text}</Line>
        <Line label="vs target">
          <Delta value={row.var_pp} />
        </Line>
        <Line label={period === "PTD" ? "vs previous period" : "vs close of the previous quarter"}>
          <Delta value={row.var_prev_pp} estimate={row.prev_is_estimate} />
        </Line>
        {countries && countries.length > 1 ? (
          <div className="mt-3 space-y-1.5 border-t border-hairline pt-3">
            {countries.map((c) => (
              <Line key={c.label} label={c.label}>
                {pct(c.chg).text} <span className="text-muted">·</span> <Delta value={c.var_pp} />
              </Line>
            ))}
          </div>
        ) : null}
      </KpiHero>
    </div>
  );
}
