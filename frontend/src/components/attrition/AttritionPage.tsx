"use client";

import { Async } from "@/components/ui/Async";
import { BarList } from "@/components/ui/BarList";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { longDate, pct } from "@/lib/format";
import { n0 } from "@/lib/hcplan";
import { useAtFilters, type AtRow, type AttritionView } from "@/lib/attrition";
import { useApi } from "@/lib/use-api";

const P = (x: number | null | undefined) => pct(x).text;
const signed = (x: number | null | undefined) => (x == null ? "—" : `${x > 0 ? "+" : ""}${n0(x)}`);

/** The Attrition sheet: headcount and its growth, voluntary / involuntary / total attrition by window, and the same by level, unit and country. */
export function AttritionPage() {
  const { query } = useAtFilters();
  const state = useApi<AttritionView>("/api/attrition/overview", query);
  return (
    <Async state={state}>
      {(v) => (
        <>
          <PageHeader
            title="Overview"
            subtitle={`${v.label}. Headcount and attrition, file of ${longDate(v.as_of)}. The 1-month and 3-month rates are annualised so the three windows can be compared.`}
          />
          <Kpis v={v} />
          <Section title="Attrition by level group">
            <RateTable caption={`${v.label}: attrition by level group`} head="Level group" rows={v.levels.filter((r) => r.label !== "Total")} total={v.levels.find((r) => r.label === "Total")} />
            <p className="mt-2 text-caption text-muted">
              Headcount and people who left are exact. The file gives the average headcount of a unit, not of each level group, so the rates by level group are estimates.
            </p>
          </Section>
          {v.tables.children.rows.length && v.tables.children.title ? (
            <Section title="Attrition by unit">
              <div className="space-y-4">
                <RateTable caption={`Attrition by ${v.tables.children.title}`} head={v.tables.children.title} rows={v.tables.children.rows} />
                <BarList
                  title="People who left, last 12 months"
                  note="Bar: separations · %: attrition rate"
                  items={v.tables.children.rows.map((r) => ({ label: r.label, value: r.total_12m.n ?? 0, share: r.total_12m.rate }))}
                  color="#5E46B4"
                  labelWidth="w-44"
                />
              </div>
              <p className="mt-2 text-caption text-muted">
                The units inside {v.label}, one level down; pick one in the filters to go further.
                {v.tables.children.hidden_inside ? " The total includes units the portal does not show, so the rows may not add up to it." : ""}
              </p>
            </Section>
          ) : null}
          {v.tables.country.rows.length ? (
            <Section title="By country">
              <RateTable caption="Attrition by country" head="Country" rows={v.tables.country.rows} />
            </Section>
          ) : null}
        </>
      )}
    </Async>
  );
}

function Kpis({ v }: { v: AttritionView }) {
  const k = v.kpi;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile label="Headcount" value={n0(k.hc_end)} sub={`${n0(k.hc_begin)} at the start of the year · ${signed(k.year_growth)} (${P(k.year_growth_pct)})`} />
        <KpiTile label="Attrition · last 12 months" value={P(k.total_12m.rate)} tone="negative" sub={`${n0(k.total_12m.n)} people left`} />
        <KpiTile label="Voluntary · 12 months" value={P(k.voluntary_12m.rate)} sub={`${n0(k.voluntary_12m.n)} people`} />
        <KpiTile label="Involuntary · 12 months" value={P(k.involuntary_12m.rate)} sub={`${n0(k.involuntary_12m.n)} people`} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile label="Attrition · last 3 months" value={P(k.total_3m.rate)} sub={`${n0(k.total_3m.n)} people · annualised`} />
        <KpiTile label="Attrition · last month" value={P(k.total_1m.rate)} sub={`${n0(k.total_1m.n)} people · annualised`} />
        <KpiTile label="Headcount growth · month" value={signed(k.monthly_growth)} sub={P(k.monthly_growth_pct)} />
        <KpiTile label="Headcount growth · quarter" value={signed(k.quarter_growth)} sub={P(k.quarter_growth_pct)} />
      </div>
    </div>
  );
}

function RateTable({ caption, head, rows, total }: { caption: string; head: string; rows: AtRow[]; total?: AtRow }) {
  const num = (key: string, header: string, render: (r: AtRow) => React.ReactNode): Column<AtRow> => ({ key, header, align: "right", render });
  const cols: Column<AtRow>[] = [
    { key: "label", header: head, render: (r) => r.label },
    num("hc", "Headcount", (r) => n0(r.hc_end)),
    num("growth", "Year growth", (r) => P(r.year_growth_pct)),
    num("vol", "Voluntary 12M", (r) => P(r.voluntary_12m.rate)),
    num("inv", "Involuntary 12M", (r) => P(r.involuntary_12m.rate)),
    num("tot", "Total 12M", (r) => <span className="font-medium">{P(r.total_12m.rate)}</span>),
    num("n", "Left 12M", (r) => n0(r.total_12m.n)),
    num("t3", "Total 3M", (r) => P(r.total_3m.rate)),
    num("t1", "Total 1M", (r) => P(r.total_1m.rate)),
  ];
  return <DataTable caption={caption} rows={rows} rowKey={(r) => r.label} columns={cols} total={total} minWidth="min-w-[720px]" />;
}
