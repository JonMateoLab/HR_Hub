"use client";

import { FilledByMonthChart, FunnelChart, PositionsByUnitChart, TaTrendChart } from "@/components/charts/TaCharts";
import { Async } from "@/components/ui/Async";
import { BarList } from "@/components/ui/BarList";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { pct } from "@/lib/format";
import { longDate } from "@/lib/format";
import { n0 } from "@/lib/hcplan";
import { useTaFilters, type CandRow, type CandTable, type PosRow, type PosTable, type RecruitingView } from "@/lib/talent";
import { TA } from "@/lib/chart-colors";
import { useApi } from "@/lib/use-api";

const P = (x: number | null | undefined) => pct(x).text;

/** The Recruiting sheet: managed demand (positions), the same by dimension, and the candidate pipeline. */
export function RecruitingPage() {
  const { query } = useTaFilters();
  const state = useApi<RecruitingView>("/api/talent/recruiting", query);
  return (
    <Async state={state}>
      {(v) => (
        <>
          <PageHeader
            title="Recruiting"
            subtitle={`${v.label}. Managed demand and candidate pipeline, ${v.month_label} (report date ${longDate(v.as_of)}).`}
          />
          <Demand v={v} />
          <Section title="Where the demand is and how candidates flow">
            <Charts v={v} />
          </Section>
          <Section title="Detail · positions by dimension">
            <div className="grid gap-4 xl:grid-cols-2">
              {v.dims.map((t) => (
                <div key={t.title} className="min-w-0">
                  <PositionsTable t={t} />
                </div>
              ))}
            </div>
            <p className="mt-2 text-caption text-muted">
              Positions: open, frozen and canceled are the requisitions&apos; positions by status; filled are the candidates in Committed Accept or Joiners. Top 10 by open positions, the rest grouped as Remaining.
              {v.dims.some((d) => d.hidden_inside) ? " Units the portal does not show are inside the totals." : ""}
            </p>
          </Section>
          <Pipeline v={v} />
          <Section title="Trend by monthly file">
            {v.trend.length > 1 ? (
              <TaTrendChart points={v.trend} title={`${v.label}: open and filled positions and candidates in process by monthly file`} />
            ) : (
              <p className="text-body text-muted">There is one monthly file so far ({v.trend[0]?.label}); the trend appears when the next month&apos;s file is saved next to it.</p>
            )}
          </Section>
        </>
      )}
    </Async>
  );
}

function Demand({ v }: { v: RecruitingView }) {
  const k = v.kpi;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile label="Positions open" value={n0(k.open)} sub={`${n0(k.open_overdue)} overdue · ${P(k.open_overdue_pct)}`} />
        <KpiTile label="Positions frozen" value={n0(k.frozen)} sub={`${n0(k.frozen_overdue)} overdue · ${P(k.frozen_overdue_pct)}`} />
        <KpiTile label="Positions canceled" value={n0(k.canceled)} sub={`${P(k.canceled_pct)} canceled`} />
        <KpiTile label="Positions filled" value={n0(k.filled)} tone="positive" sub={`${P(k.filled_pct)} filled · Committed accept ${n0(k.committed)} · Joiners ${n0(k.joiners)}`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        {v.filled_by_month.length ? (
          <div>
            <p className="mb-2 text-body font-semibold text-ink">
              Demand filled by month <span className="text-caption font-normal text-muted">Joiners + Committed accept · start date</span>
            </p>
            <FilledByMonthChart points={v.filled_by_month} title={`${v.label}: filled positions by start month`} />
          </div>
        ) : (
          <p className="text-body text-muted">No filled positions with a start date for this selection.</p>
        )}
        <div className="space-y-4">
          <BarList
            title="Open demand ageing (reqs)"
            note="Days since the requisition status date"
            items={v.ageing.map((a) => ({ label: a.label, value: a.n, share: a.pct, color: TA.open }))}
            labelWidth="w-20"
          />
          <BarList
            title="Open demand overdue (positions)"
            note="Days since the target start date"
            items={v.overdue_ageing.map((a) => ({ label: a.label, value: a.n, share: a.pct }))}
            color={TA.open}
            labelWidth="w-20"
          />
        </div>
      </div>
    </div>
  );
}

const num = (render: (r: PosRow) => React.ReactNode, key: string, header: string): Column<PosRow> => ({ key, header, align: "right", render });

function PositionsTable({ t }: { t: PosTable }) {
  const rows = t.remaining ? [...t.rows, t.remaining] : t.rows;
  const cols: Column<PosRow>[] = [
    { key: "label", header: t.title, render: (r) => r.label },
    num((r) => n0(r.open), "open", "Open"),
    num((r) => n0(r.frozen), "frozen", "Frozen"),
    num((r) => n0(r.canceled), "canceled", "Canceled"),
    num((r) => <span className="text-positive">{n0(r.filled)}</span>, "filled", "Filled"),
    num((r) => n0(r.total), "total", "Total"),
    num((r) => P(r.filled_pct), "pct", "% filled"),
  ];
  return <DataTable caption={`Positions by ${t.title}`} rows={rows} rowKey={(r) => r.label} columns={cols} total={t.total} minWidth="min-w-[560px]" />;
}

function Pipeline({ v }: { v: RecruitingView }) {
  const p = v.pipeline;
  const k = p.kpi;
  return (
    <Section title="Pipeline candidates">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile label="Candidates in process" value={n0(k.in_process)} sub={`${P(k.in_process_pct)} of ${n0(k.total)} · Screen → Offer`} />
        <KpiTile label="Candidates rejected" value={n0(k.rejected)} sub={`${P(k.rejected_pct)} of total`} />
        <KpiTile label="Candidates declined" value={n0(k.declined)} sub={`${P(k.declined_pct)} of total`} />
        <KpiTile label="Offers extended" value={n0(k.offers)} sub={`${P(k.offers_pct)} of total`} />
        <KpiTile label="Offer rejected" value={n0(k.offer_rejected)} tone={k.offer_rejected ? "negative" : undefined} sub={`${P(k.offer_rejected_pct)} of offers`} />
        <KpiTile label="Committed accept" value={n0(k.committed)} sub={`${P(k.committed_pct)} of offers`} />
        <KpiTile label="Joiners" value={n0(k.joiners)} tone="positive" sub={`${P(k.joiners_pct)} of offers`} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3 [&>*]:min-w-0">
        <BarList title="Pipeline by current stage" note="Candidates in process" items={p.stages.map((s) => ({ label: s.label, value: s.n, share: s.pct }))} color={TA.open} labelWidth="w-28" />
        <BarList title="Offer rejection reasons" note="Rejected offers" items={p.reasons.slice(0, 8).map((s) => ({ label: s.label, value: s.n, share: s.pct }))} color={TA.rejected} labelWidth="w-36" />
        <BarList title="Joiners by source" note="Status Joiners" items={p.sources.map((s) => ({ label: s.label, value: s.n, share: s.pct }))} color={TA.filled} labelWidth="w-32" />
      </div>
      <div className="mt-4 grid gap-4">
        {v.cand_tables.map((t) => (
          <div key={t.title} className="min-w-0">
            <CandidatesTable t={t} />
          </div>
        ))}
      </div>
    </Section>
  );
}

function CandidatesTable({ t }: { t: CandTable }) {
  const rows = t.remaining ? [...t.rows, t.remaining] : t.rows;
  const n = (key: keyof CandRow, header: string, cls = ""): Column<CandRow> => ({ key: String(key), header, align: "right", render: (r) => <span className={cls}>{n0(r[key] as number)}</span> });
  const cols: Column<CandRow>[] = [
    { key: "label", header: `Candidates · ${t.title}`, render: (r) => r.label },
    n("in_process", "In process"),
    n("rejected", "Rejected"),
    n("declined", "Declined"),
    n("offer_rejected", "Offer rejected"),
    n("committed", "Committed accept"),
    n("joiners", "Joiners", "text-positive"),
  ];
  return <DataTable caption={`Candidates by ${t.title}`} rows={rows} rowKey={(r) => r.label} columns={cols} total={t.total} minWidth="min-w-[620px]" />;
}

function Charts({ v }: { v: RecruitingView }) {
  const unit = v.dims.find((d) => d.title === "Org Unit L3");
  const rows = unit ? (unit.remaining ? [...unit.rows, unit.remaining] : unit.rows) : [];
  const k = v.pipeline.kpi;
  const accepted = k.committed + k.joiners;
  const steps = [
    { label: "Candidates", value: k.total, of_prev: null },
    { label: "Offers extended", value: k.offers, of_prev: k.total ? k.offers / k.total : null },
    { label: "Offers accepted", value: accepted, of_prev: k.offers ? accepted / k.offers : null },
    { label: "Joiners", value: k.joiners, of_prev: accepted ? k.joiners / accepted : null },
  ];
  return (
    <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
      <div>
        <p className="mb-2 text-body font-semibold text-ink">
          Positions by Org Unit L3 <span className="text-caption font-normal text-muted">Open · frozen · canceled · filled</span>
        </p>
        <PositionsByUnitChart rows={rows} title={`${v.label}: positions by Org Unit L3`} />
      </div>
      <div>
        <p className="mb-2 text-body font-semibold text-ink">
          Candidate funnel <span className="text-caption font-normal text-muted">Offers accepted = committed accept + joiners</span>
        </p>
        <FunnelChart steps={steps} title={`${v.label}: candidate funnel`} />
        <p className="mt-2 text-caption text-muted">
          {pct(steps[1]?.of_prev).text} of the candidates reach an offer; {pct(steps[2]?.of_prev).text} of the offers are accepted; {pct(steps[3]?.of_prev).text} of the accepted have already joined.
        </p>
      </div>
    </div>
  );
}
