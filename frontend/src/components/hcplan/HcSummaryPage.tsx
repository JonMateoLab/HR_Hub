"use client";

import { FlowChart, HeadcountChart } from "@/components/charts/HcChart";
import { Async } from "@/components/ui/Async";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { HcDelta } from "@/components/ui/HcDelta";
import { KpiHero, KpiTile, Line } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import {
  changePct,
  dn0,
  n0,
  rate,
  ratePp,
  srate,
  type EvolutionView,
  type FyMetrics,
  type InvoluntaryRow,
  type InvoluntaryView,
  type SegmentRow,
  type SegmentsView,
} from "@/lib/hcplan";
import { useHcFilters } from "@/lib/hcfilters";
import { useApi } from "@/lib/use-api";
import { PlanNote, sourceLine } from "./shared";

const isTotal = (r: SegmentRow) => r.key === "Total";

/** The home page of HC Plan: the plan year against the year before, by segment, as in the TP&O dashboard. */
export function HcSummaryPage() {
  const { query } = useHcFilters(); // the whole summary follows the filters of the left column
  const seg = useApi<SegmentsView>("/api/hcplan/segments", query);
  const inv = useApi<InvoluntaryView>("/api/hcplan/involuntary");
  return (
    <Async state={seg}>
      {(s) => {
        const { meta } = s;
        const total = s.rows.find(isTotal);
        const rows = s.rows.filter((r) => !isTotal(r));
        const c: Cols = { by: s.by ?? "segment", rows, total, fy: meta.fy_label, prior: meta.prior_label };
        return (
          <>
            <PageHeader title={`HC Plan ${meta.fy_label}`} subtitle={`Headcount, joiners, exits and promotions of SPP Iberia against ${meta.prior_label}. ${sourceLine(meta)}.`} />
            {total ? <Kpis row={total} fy={meta.fy_label} prior={meta.prior_label} /> : null}
            <Trajectory />
            <Section title="Headcount: levels and growth">
              <HeadcountTable {...c} />
              <p className="mt-2 text-caption text-muted">
                {c.by === "unit" ? "SPP (the MU) by Org Unit 3; hidden units are not listed but are inside the Total. " : "Total is the sum of the five segments; ACN Construct (Boslan) is a line inside the MU, so it is not added again. "}Organic growth is organic joiners minus exits, as a percentage of the start of the year.
              </p>
            </Section>
            <Section title="Joiners">
              <JoinersTable {...c} />
            </Section>
            <Section title="Exits and attrition">
              <ExitsTable {...c} />
              <p className="mt-2 text-caption text-muted">Exits are voluntary plus involuntary. The rate divides by the average of the start and the end of the year.</p>
            </Section>
            <Section title="Promotions">
              <PromotionsTable {...c} />
            </Section>
            <Section title="Involuntary exits by country and quarter">
              <Async state={inv} compact>
                {(v) => <InvoluntaryTable rows={v.rows} fy={meta.fy_label} prior={meta.prior_label} />}
              </Async>
            </Section>
          </>
        );
      }}
    </Async>
  );
}

function Kpis({ row, fy, prior }: { row: SegmentRow; fy: string; prior: string }) {
  const c = row.cur;
  const p = row.prior;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <KpiHero label={`Headcount at the end of ${fy} (plan)`} value={n0(c.end)}>
          <Line label={`Start of ${fy}`}>{n0(c.beg)}</Line>
          <Line label={`vs ${prior} end`}>
            <HcDelta value={c.end - p.end} text={`${dn0(c.end - p.end)} (${changePct(c.end, p.end)})`} />
          </Line>
          <Line label={`${prior} end`}>{n0(p.end)}</Line>
        </KpiHero>
        <KpiHero label={`Attrition rate ${fy}`} value={rate(c.attr_rate)}>
          <Line label="Voluntary">{rate(c.vol_rate)}</Line>
          <Line label="Involuntary">{rate(c.inv_rate)}</Line>
          <Line label={`vs ${prior} (${rate(p.attr_rate)})`}>
            <HcDelta value={(c.attr_rate ?? 0) - (p.attr_rate ?? 0)} text={ratePp(c.attr_rate, p.attr_rate)} goodWhen="down" />
          </Line>
        </KpiHero>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile
          label={`Joiners ${fy}`}
          value={n0(c.tot_j)}
          sub={<HcDelta value={c.tot_j - p.tot_j} text={`${dn0(c.tot_j - p.tot_j)} vs ${prior} (${changePct(c.tot_j, p.tot_j)})`} />}
        />
        <KpiTile
          label={`Exits ${fy}`}
          value={n0(c.tot_a)}
          sub={<HcDelta value={c.tot_a - p.tot_a} text={`${dn0(c.tot_a - p.tot_a)} vs ${prior} (${changePct(c.tot_a, p.tot_a)})`} goodWhen="down" />}
        />
        <KpiTile
          label={`Promotions ${fy}`}
          value={n0(c.promos)}
          sub={<HcDelta value={c.promos - p.promos} text={`${dn0(c.promos - p.promos)} vs ${prior} (${changePct(c.promos, p.promos)})`} />}
        />
        <KpiTile
          label={`Organic growth ${fy}`}
          value={srate(c.pct_org)}
          sub={<HcDelta value={(c.pct_org ?? 0) - (p.pct_org ?? 0)} text={`${ratePp(c.pct_org, p.pct_org)} vs ${prior}`} />}
          tone={(c.pct_org ?? 0) < 0 ? "negative" : "positive"}
        />
      </div>
    </div>
  );
}

function Trajectory() {
  const { query } = useHcFilters(); // the segment, Org Unit and country of the left column
  const evo = useApi<EvolutionView>("/api/hcplan/evolution", query);
  return (
    <Section title="Trajectory of the plan year">
      <Async state={evo} compact>
        {(ev) => (
          <>
            <p className="mb-3 text-caption text-muted">{ev.label}</p>
            <div className="grid gap-4 lg:grid-cols-2">
              <HeadcountChart points={ev.points} title={`${ev.label}: headcount at the end of each period`} />
              <FlowChart points={ev.points} title={`${ev.label}: joiners and exits in each period`} />
            </div>
            <PlanNote meta={ev.meta} />
          </>
        )}
      </Async>
    </Section>
  );
}

interface Cols {
  /** What the rows are: the segments, or (for the MU / SPP) its Org Unit 3. */
  by: "segment" | "unit";
  rows: SegmentRow[];
  total: SegmentRow | undefined;
  fy: string;
  prior: string;
}

function segTable(caption: string, c: Cols, columns: Column<SegmentRow>[]) {
  return <DataTable caption={caption} rows={c.rows} total={c.total} rowKey={(r) => r.key} columns={columns} minWidth="min-w-[720px]" />;
}

const labelCol = (c: Cols): Column<SegmentRow> => ({ key: "label", header: c.by === "unit" ? "Org Unit 3" : "Segment", render: (r) => r.label });

function HeadcountTable(c: Cols) {
  const m = (f: (x: FyMetrics) => string, which: "cur" | "prior") => (r: SegmentRow) => f(r[which]);
  return segTable(`Headcount by ${c.by === "unit" ? "Org Unit 3" : "segment"}`, c, [
    labelCol(c),
    { key: "p_beg", header: `${c.prior} start`, align: "right", render: m((x) => n0(x.beg), "prior") },
    { key: "p_end", header: `${c.prior} end`, align: "right", render: m((x) => n0(x.end), "prior") },
    { key: "p_org", header: `${c.prior} % org.`, align: "right", render: m((x) => srate(x.pct_org), "prior") },
    { key: "c_beg", header: `${c.fy} start`, align: "right", render: m((x) => n0(x.beg), "cur") },
    { key: "c_end", header: `${c.fy} end (plan)`, align: "right", render: m((x) => n0(x.end), "cur"), sort: (r) => r.cur.end },
    { key: "c_org", header: `${c.fy} % org.`, align: "right", render: m((x) => srate(x.pct_org), "cur") },
    { key: "c_inorg", header: `${c.fy} % inorg.`, align: "right", render: m((x) => (x.pct_inorg ? srate(x.pct_inorg) : "—"), "cur") },
    { key: "d_end", header: "Δ end", align: "right", render: (r) => <HcDelta value={r.cur.end - r.prior.end} text={dn0(r.cur.end - r.prior.end)} />, sort: (r) => r.cur.end - r.prior.end },
    { key: "d_pct", header: "Δ %", align: "right", render: (r) => <HcDelta value={r.cur.end - r.prior.end} text={changePct(r.cur.end, r.prior.end)} /> },
  ]);
}

function JoinersTable(c: Cols) {
  return segTable(`Joiners by ${c.by === "unit" ? "Org Unit 3" : "segment"}`, c, [
    labelCol(c),
    { key: "cur", header: c.fy, align: "right", render: (r) => n0(r.cur.tot_j), sort: (r) => r.cur.tot_j },
    { key: "org", header: "of which organic", align: "right", render: (r) => n0(r.cur.org_j) },
    { key: "inorg", header: "of which inorganic", align: "right", render: (r) => (r.cur.inorg_j ? n0(r.cur.inorg_j) : "—") },
    { key: "prior", header: c.prior, align: "right", render: (r) => n0(r.prior.tot_j) },
    { key: "d", header: "Δ", align: "right", render: (r) => <HcDelta value={r.cur.tot_j - r.prior.tot_j} text={dn0(r.cur.tot_j - r.prior.tot_j)} />, sort: (r) => r.cur.tot_j - r.prior.tot_j },
    { key: "dp", header: "Δ %", align: "right", render: (r) => <HcDelta value={r.cur.tot_j - r.prior.tot_j} text={changePct(r.cur.tot_j, r.prior.tot_j)} /> },
  ]);
}

function ExitsTable(c: Cols) {
  return segTable(`Exits by ${c.by === "unit" ? "Org Unit 3" : "segment"}`, c, [
    labelCol(c),
    { key: "cur", header: `${c.fy} exits`, align: "right", render: (r) => n0(r.cur.tot_a), sort: (r) => r.cur.tot_a },
    { key: "vol", header: "Voluntary", align: "right", render: (r) => n0(r.cur.vol_a) },
    { key: "inv", header: "Involuntary", align: "right", render: (r) => n0(r.cur.inv_a), sort: (r) => r.cur.inv_a },
    { key: "rate", header: `Rate ${c.fy}`, align: "right", render: (r) => rate(r.cur.attr_rate), sort: (r) => r.cur.attr_rate },
    { key: "prior", header: `${c.prior} exits`, align: "right", render: (r) => n0(r.prior.tot_a) },
    { key: "prate", header: `Rate ${c.prior}`, align: "right", render: (r) => rate(r.prior.attr_rate) },
    {
      key: "d",
      header: "Δ rate",
      align: "right",
      render: (r) => <HcDelta value={(r.cur.attr_rate ?? 0) - (r.prior.attr_rate ?? 0)} text={ratePp(r.cur.attr_rate, r.prior.attr_rate)} goodWhen="down" />,
      sort: (r) => (r.cur.attr_rate ?? 0) - (r.prior.attr_rate ?? 0),
    },
  ]);
}

function PromotionsTable(c: Cols) {
  return segTable(`Promotions by ${c.by === "unit" ? "Org Unit 3" : "segment"}`, c, [
    labelCol(c),
    { key: "cur", header: c.fy, align: "right", render: (r) => n0(r.cur.promos), sort: (r) => r.cur.promos },
    { key: "rate", header: `Rate ${c.fy}`, align: "right", render: (r) => rate(r.cur.promo_rate) },
    { key: "prior", header: c.prior, align: "right", render: (r) => n0(r.prior.promos) },
    { key: "prate", header: `Rate ${c.prior}`, align: "right", render: (r) => rate(r.prior.promo_rate) },
    { key: "d", header: "Δ", align: "right", render: (r) => <HcDelta value={r.cur.promos - r.prior.promos} text={dn0(r.cur.promos - r.prior.promos)} /> },
    {
      key: "dr",
      header: "Δ rate",
      align: "right",
      render: (r) => <HcDelta value={(r.cur.promo_rate ?? 0) - (r.prior.promo_rate ?? 0)} text={ratePp(r.cur.promo_rate, r.prior.promo_rate)} />,
    },
  ]);
}

function InvoluntaryTable({ rows, fy, prior }: { rows: InvoluntaryRow[]; fy: string; prior: string }) {
  const body = rows.filter((r) => !r.total);
  const total = rows.find((r) => r.total);
  const q = (i: number): Column<InvoluntaryRow> => ({
    key: `q${i}`,
    header: `Q${i + 1}`,
    align: "right",
    render: (r) => <span className={r.q_actual[i] ? "" : "italic text-muted"}>{n0(r.q[i])}</span>,
  });
  return (
    <>
      <DataTable
        caption="Involuntary exits by country and quarter"
        rows={body}
        total={total}
        rowKey={(r) => r.label}
        minWidth="min-w-[640px]"
        columns={[
          { key: "label", header: "Country", render: (r) => r.label },
          { key: "prior", header: prior, align: "right", render: (r) => n0(r.prior) },
          q(0),
          q(1),
          q(2),
          q(3),
          { key: "cur", header: fy, align: "right", render: (r) => n0(r.cur), sort: (r) => r.cur },
          { key: "d", header: "Δ", align: "right", render: (r) => <HcDelta value={r.cur - r.prior} text={dn0(r.cur - r.prior)} goodWhen="down" /> },
          { key: "dp", header: "Δ %", align: "right", render: (r) => <HcDelta value={r.cur - r.prior} text={changePct(r.cur, r.prior)} goodWhen="down" /> },
        ]}
      />
      <p className="mt-2 text-caption text-muted">Quarters in italics include months that are still plan. Each country adds the MU, ATC and GO of that country.</p>
    </>
  );
}
