"use client";

import { FlowChart, HeadcountChart } from "@/components/charts/HcChart";
import { Async } from "@/components/ui/Async";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { HcDelta } from "@/components/ui/HcDelta";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { dn0, n0, periodName, type EvolutionView, type PeriodPoint } from "@/lib/hcplan";
import { useHcFilters } from "@/lib/hcfilters";
import { useApi } from "@/lib/use-api";
import { PlanNote, sourceLine } from "./shared";

const columns = (showType: boolean): Column<PeriodPoint>[] => [
  { key: "label", header: "Period", render: (p) => periodName(p) },
  ...(showType
    ? [
        {
          key: "type",
          header: "Type",
          render: (p: PeriodPoint) => <span className={p.actual ? "" : "italic text-muted"}>{p.actual ? "Actual" : "Plan"}</span>,
        } as Column<PeriodPoint>,
      ]
    : []),
  { key: "beg", header: "Start", align: "right", render: (p) => n0(p.beg) },
  { key: "end", header: "End", align: "right", render: (p) => n0(p.end) },
  { key: "net", header: "Net change", align: "right", render: (p) => <HcDelta value={p.net} text={dn0(p.net)} /> },
  { key: "j", header: "Joiners", align: "right", render: (p) => n0(p.tot_j) },
  { key: "a", header: "Exits", align: "right", render: (p) => n0(p.tot_a) },
  { key: "v", header: "of which voluntary", align: "right", render: (p) => n0(p.vol_a) },
  { key: "i", header: "of which involuntary", align: "right", render: (p) => n0(p.inv_a) },
  { key: "p", header: "Promotions", align: "right", render: (p) => n0(p.promos) },
];

/** Period by period of the plan year (and the year before), for the five segments together or one of them. */
export function HcEvolutionPage() {
  const { query } = useHcFilters(); // the segment, Org Unit and country of the left column
  const evo = useApi<EvolutionView>("/api/hcplan/evolution", query);
  return (
    <>
      <PageHeader title="Evolution" subtitle="Headcount, joiners, exits and promotions period by period. Quarters Q3 and Q4 of the plan are quarter totals." />
      <Async state={evo}>
        {(ev) => (
          <>
            <p className="mb-4 text-body text-muted">
              {ev.label} · {ev.meta.fy_label} · {sourceLine(ev.meta)}
            </p>
            <div className="grid gap-4 lg:grid-cols-2">
              <HeadcountChart points={ev.points} title={`${ev.label}: headcount at the end of each period`} />
              <FlowChart points={ev.points} title={`${ev.label}: joiners and exits in each period`} />
            </div>
            <PlanNote meta={ev.meta} />
            <Section title={`${ev.meta.fy_label}, period by period`}>
              <DataTable caption={`${ev.label}, ${ev.meta.fy_label} by period`} rows={ev.points} rowKey={(p) => p.label} columns={columns(true)} minWidth="min-w-[820px]" />
            </Section>
            <Section title={`${ev.meta.prior_label}, month by month (actuals)`}>
              <DataTable caption={`${ev.label}, ${ev.meta.prior_label} by period`} rows={ev.prior_points} rowKey={(p) => p.label} columns={columns(false)} minWidth="min-w-[760px]" />
            </Section>
          </>
        )}
      </Async>
    </>
  );
}
