"use client";

import { Fragment, type ReactNode } from "react";
import { CoverageChart, EntryChart, SplitChart } from "@/components/charts/TaCharts";
import { Async } from "@/components/ui/Async";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { ScrollX } from "@/components/ui/ScrollX";
import { fte, longDate } from "@/lib/format";
import {
  useTaFilters,
  type EntryMix,
  type PartnerDetailRow,
  type PartnerFigures,
  type PartnersView,
} from "@/lib/talent";
import { useApi } from "@/lib/use-api";

const n = (x: number | null | undefined) => (x === null || x === undefined ? "—" : fte(x, Math.abs(x - Math.round(x)) < 0.05 ? 0 : 1).text);
const pctOf = (a: number, b: number) => (b > 0 ? `${fte((a / b) * 100, 0).text} %` : "—");
const cover = (r: PartnerFigures) => r.j + r.c;

/** A row of any of the tables: its label, the figures and, where there is one, the ATP, the attrition and last year's hires. */
interface Row extends PartnerFigures {
  label: string;
  atp?: number | null;
  at?: number | null;
  h26?: number | null;
  entry?: EntryMix;
}

type Tone = "neg" | "pos" | null;
const TONE = { neg: "text-negative", pos: "text-positive" } as const;

interface Group {
  name: string;
  cls: string;
  cols: { head: string; cell: (r: Row, total: boolean) => [ReactNode, Tone?] }[];
}

const HEAD = {
  ink: "bg-ink text-surface",
  accent: "bg-accent text-on-accent",
  muted: "bg-muted text-surface",
  sunken: "bg-sunken text-ink",
} as const;

/** The columns of the «against the ATP» tables (by unit and by quarter). */
function atpGroups(quarter: boolean): Group[] {
  const pending = (r: Row) => (r.atp == null ? null : r.atp - cover(r));
  const after = (r: Row) => (r.atp == null ? null : r.atp - cover(r) - r.o);
  const last = (r: Row, v: number | null): [ReactNode, Tone] => [n(v), v === null ? null : v < -0.05 ? "neg" : null];
  return [
    ...(quarter ? [{ name: "Last year", cls: HEAD.muted, cols: [{ head: "Hires FY26", cell: (r: Row) => [n(r.h26)] as [ReactNode] }] }] : []),
    { name: "Plan", cls: HEAD.ink, cols: [{ head: "ATP FY27", cell: (r: Row) => [n(r.atp)] as [ReactNode] }, { head: "Attrition", cell: (r: Row) => [n(r.at)] as [ReactNode] }] },
    {
      name: "Demand and hires",
      cls: HEAD.accent,
      cols: [
        { head: "Open demand", cell: (r) => [n(r.o)] },
        { head: "Joiners", cell: (r) => [n(r.j)] },
        { head: "Committed Accept", cell: (r) => [n(r.c)] },
        { head: "Joiners + CA", cell: (r) => [n(cover(r))] },
      ],
    },
    {
      name: "Against the ATP",
      cls: HEAD.sunken,
      cols: [
        { head: "% of ATP covered", cell: (r) => [r.atp ? pctOf(cover(r), r.atp) : "—"] },
        { head: "Pending to cover", cell: (r) => last(r, pending(r)) },
        { head: "Pending after open demand", cell: (r) => last(r, after(r)) },
      ],
    },
  ];
}

/** The 10K/15K and ExTeam parts of every figure. */
const SPLIT_GROUPS: Group[] = [
  { name: "Open demand", cls: HEAD.accent, cols: [{ head: "Total", cell: (r) => [n(r.o)] }, { head: "10K/15K", cell: (r) => [n(r.ok)] }, { head: "ExTeam", cell: (r) => [n(r.oe)] }] },
  { name: "Joiners", cls: HEAD.ink, cols: [{ head: "Total", cell: (r) => [n(r.j)] }, { head: "10K/15K", cell: (r) => [n(r.jk)] }, { head: "ExTeam", cell: (r) => [n(r.je)] }] },
  { name: "Committed Accept", cls: HEAD.muted, cols: [{ head: "Total", cell: (r) => [n(r.c)] }, { head: "10K/15K", cell: (r) => [n(r.ck)] }, { head: "ExTeam", cell: (r) => [n(r.ce)] }] },
  {
    name: "Open demand + Joiners + CA",
    cls: HEAD.sunken,
    cols: [
      { head: "Total", cell: (r) => [n(r.o + cover(r))] },
      { head: "% 10K/15K", cell: (r) => [pctOf(r.ok + r.jk + r.ck, r.o + cover(r))] },
      { head: "ExTeam", cell: (r) => [n(r.oe + r.je + r.ce)] },
    ],
  },
];

/** Entry Level, Apprentice and Expert, of the open demand and of the joiners. */
function entryGroups(): Group[] {
  const part = (k: "o" | "j"): Group["cols"] => {
    const g = (r: Row) => r.entry?.[k] ?? { E: 0, A: 0, X: 0 };
    return [
      { head: "Entry Level", cell: (r) => [n(g(r).E)] },
      { head: "Apprentice", cell: (r) => [n(g(r).A)] },
      { head: "Expert", cell: (r) => [n(g(r).X)] },
      { head: "Total", cell: (r) => [n(g(r).E + g(r).A + g(r).X)] },
      { head: "% Entry", cell: (r) => [pctOf(g(r).E, g(r).E + g(r).A + g(r).X)] },
    ];
  };
  return [
    { name: "Open demand", cls: HEAD.accent, cols: part("o") },
    { name: "Joiners", cls: HEAD.ink, cols: part("j") },
  ];
}

/** A table in the format of the HC Plan «Current» sheet: coloured group headers, a pinned first column and a total row. */
function FigTable({ caption, first, groups, rows, total }: { caption: string; first: string; groups: Group[]; rows: Row[]; total?: Row }) {
  const cols = groups.reduce((a, g) => a + g.cols.length, 0);
  const line = (r: Row, isTotal: boolean) => (
    <tr key={r.label + (isTotal ? "·total" : "")} className={isTotal ? "bg-sunken font-semibold" : "hover:bg-canvas"}>
      <td className={`sticky left-0 z-10 whitespace-nowrap px-3 py-2 text-left ${isTotal ? "border-t-2 border-ink/20 bg-sunken" : "border-b border-hairline bg-surface"}`}>{r.label}</td>
      {groups.map((g) =>
        g.cols.map((c, i) => {
          const [text, t] = c.cell(r, isTotal);
          return (
            <td key={`${g.name}${c.head}`} className={`num whitespace-nowrap px-3 py-2 text-right ${isTotal ? "border-t-2 border-ink/20" : "border-b border-hairline"} ${i === 0 ? "border-l border-hairline" : ""} ${t ? TONE[t] : ""}`}>
              {text}
            </td>
          );
        }),
      )}
    </tr>
  );
  return (
    <ScrollX className="rounded-2xl border border-hairline bg-surface shadow-card">
      <table className="w-full border-collapse text-body" style={{ minWidth: `${150 + 84 * cols}px` }}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th rowSpan={2} scope="col" className="sticky left-0 z-10 border-b border-hairline bg-sunken px-3 py-2 text-left text-caption font-semibold text-muted">
              {first}
            </th>
            {groups.map((g) => (
              <th key={g.name} colSpan={g.cols.length} scope="colgroup" className={`border-l border-surface px-3 py-2 text-center text-caption font-semibold ${g.cls}`}>
                {g.name}
              </th>
            ))}
          </tr>
          <tr>
            {groups.map((g) => (
              <Fragment key={g.name}>
                {g.cols.map((c, i) => (
                  <th key={c.head} scope="col" className={`whitespace-nowrap border-b border-hairline bg-sunken px-3 py-2 text-right text-caption font-semibold text-muted ${i === 0 ? "border-l border-hairline" : ""}`}>
                    {c.head}
                  </th>
                ))}
              </Fragment>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => line(r, false))}
          {total ? line(total, true) : null}
        </tbody>
      </table>
    </ScrollX>
  );
}

/** The Partners sheet: open demand, joiners and committed accepts against the ATP, by Reinvention Partner and quarter. */
export function PartnersPage() {
  const { query } = useTaFilters();
  const state = useApi<PartnersView>("/api/talent/partners", { country: query.country, l1: query.l1, l2: query.l2, l3: query.l3, level: query.level });
  return (
    <Async state={state}>
      {(v) => {
        const k = v.kpi;
        const label = v.filters.l3 ?? v.filters.l2 ?? v.filters.l1 ?? "All Org Units";
        const unitRows: Row[] = v.by_unit.rows.map((r) => ({ ...r, label: r.unit }));
        const unitTotal: Row = { ...v.by_unit.total, label: "Total" };
        const qRows: Row[] = v.by_quarter.rows.map((r) => ({ ...r, label: r.q }));
        const qTotal: Row = { ...v.by_quarter.total, label: "Total FY27", entry: undefined };
        const qEntryTotal: Row = { ...v.by_unit.total, label: "Total FY27" };
        const atpOk = v.atp_on && k.atp !== null;
        const pend = atpOk ? (k.atp as number) - k.covered : null;
        const after = pend === null ? null : pend - k.o;
        return (
          <>
            <PageHeader
              title="Partners"
              subtitle={`${label}${v.filters.country ? ` · ${v.filters.country}` : ""}. Open demand, joiners and committed accepts against the ATP, by Org Unit L3, ${v.month_label} (report date ${longDate(v.as_of)}).`}
            />
            {v.plan_available ? null : (
              <p role="note" className="mb-4 rounded-md border border-hairline bg-sunken px-3 py-2 text-body text-muted">
                The ATP export of the HC Plan is not available, so the ATP, the attrition and last year&apos;s hires show «—».
              </p>
            )}
            {v.plan_available && !v.atp_on ? (
              <p role="note" className="mb-4 rounded-md border border-hairline bg-sunken px-3 py-2 text-body text-muted">
                The plan is cut by unit, country and quarter only, so with a management level selected the ATP, the attrition and last year&apos;s hires show «—».
              </p>
            ) : null}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <KpiTile label="ATP FY27" value={n(k.atp)} sub="Organic joiners of the plan, sum of the units" />
              <KpiTile label="Open demand" value={n(k.o)} sub={`10K/15K ${n(k.ok)} · ExTeam ${n(k.oe)}`} />
              <KpiTile label="Joiners" value={n(k.j)} sub={`10K/15K ${n(k.jk)} · ExTeam ${n(k.je)}`} tone="positive" />
              <KpiTile label="Committed Accept" value={n(k.c)} sub={`10K/15K ${n(k.ck)} · ExTeam ${n(k.ce)}`} />
              <KpiTile label="Joiners + CA (covered)" value={n(k.covered)} sub={atpOk ? `${pctOf(k.covered, k.atp as number)} of the ATP · 10K/15K ${n(k.jk + k.ck)} · ExTeam ${n(k.je + k.ce)}` : `10K/15K ${n(k.jk + k.ck)} · ExTeam ${n(k.je + k.ce)}`} />
              <KpiTile label="Pending to cover" value={n(pend)} sub={atpOk && pend !== null ? `${pctOf(pend, k.atp as number)} of the ATP (ATP − joiners − CA)` : "ATP − joiners − CA"} />
              <KpiTile label="Pending after open demand" value={n(after)} sub="Negative: the open demand is more than what is missing" tone={after !== null && after < 0 ? "negative" : undefined} />
              <KpiTile label="Attrition FY27" value={n(k.at)} sub="Voluntary + involuntary, HC Plan. Commercial and Client Groups have none of their own" />
            </div>

            <Section title="Compliance against the ATP, by quarter">
              <div className="space-y-4">
                <CoverageChart
                  title={`${label}: ATP against joiners, committed accepts and open demand, by quarter`}
                  points={v.by_quarter.rows.map((r) => ({ label: r.q, atp: r.atp, joiners: r.j, committed: r.c, open: r.o }))}
                />
                <FigTable caption="By quarter" first="Quarter" groups={atpGroups(true)} rows={qRows} total={qTotal} />
                {!v.filters.l3 && v.coverage.length > 0 ? (
                  <div className="space-y-4">
                    <CoverMatrix title="Covered / ATP" v={v} kind="cover" />
                    <CoverMatrix title="Pending after open demand" v={v} kind="pending" />
                  </div>
                ) : null}
              </div>
            </Section>

            <Section title={v.filters.l3 ? "The unit" : "By Org Unit L3"}>
              <div className="space-y-4">
                <CoverageChart
                  atpAsBar
                  title="ATP against joiners, committed accepts and open demand, by unit"
                  points={v.by_unit.rows.slice(0, 12).map((r) => ({ label: r.unit, atp: r.atp, joiners: r.j, committed: r.c, open: r.o }))}
                />
                <FigTable caption="By unit" first="Org Unit L3" groups={atpGroups(false)} rows={unitRows} total={unitTotal} />
                <h3 className="eyebrow">Of them: 10K/15K and ExTeam</h3>
                <FigTable caption="10K/15K and ExTeam by unit" first="Org Unit L3" groups={SPLIT_GROUPS} rows={unitRows} total={unitTotal} />
                {v.by_unit.count > v.by_unit.shown ? (
                  <p className="text-caption text-muted">
                    The {n(v.by_unit.shown)} units with the most ATP (or demand) of {n(v.by_unit.count)}; the rest are inside the totals. Narrow with the Org Unit filters on the left to see others.
                  </p>
                ) : null}
                {v.by_unit.hidden_inside ? <p className="text-caption text-muted">Units the portal does not show are inside the totals.</p> : null}
              </div>
            </Section>

            <Section title="Entry vs Expert">
              <p className="mb-3 text-body text-muted">Open demand and joiners by the Workday Job Type: Entry Level, Apprentice and Experienced (Expert).</p>
              <div className="space-y-4">
                <div className="grid gap-4 xl:grid-cols-2">
                  <EntryChart title="Open demand by profile type" rows={unitRows.slice(0, 15).map((r) => ({ label: r.label, ...(r.entry?.o ?? { E: 0, A: 0, X: 0 }) }))} />
                  <EntryChart title="Joiners by profile type" rows={unitRows.slice(0, 15).map((r) => ({ label: r.label, ...(r.entry?.j ?? { E: 0, A: 0, X: 0 }) }))} />
                </div>
                <FigTable caption="Entry vs Expert by unit" first="Org Unit L3" groups={entryGroups()} rows={unitRows} total={unitTotal} />
                <FigTable caption="Entry vs Expert by quarter" first="Quarter" groups={entryGroups()} rows={qRows} total={qEntryTotal} />
              </div>
            </Section>

            {v.detail ? <Detail v={v} unit={v.detail.unit} l4={v.detail.by_l4} skill={v.detail.by_skill} /> : null}

            <Section title="Data and assumptions">
              <div className="space-y-2 text-body text-muted">
                <p>
                  <b className="text-ink">Perimeter:</b> every Org Unit and country of the Recruiting file; the filters on the left narrow it (Org Unit L1, L2, L3, country, management level). A unit name that exists under several parents shows its Org Unit L2. Units the portal does not show are inside the totals.</p>
                <p>
                  <b className="text-ink">FY27:</b> start dates from 1 September 2026 to 31 August 2027. <b className="text-ink">Open demand:</b> positions of the requisitions in status Open; a start date after the year counts in Q4 and requisitions with 0 positions add nothing.
                  <b className="text-ink"> Joiners and Committed Accept:</b> candidates, one position each, with a start date in FY27. <b className="text-ink">Covered</b> = joiners + committed accepts; the open demand is not added to them, only compared with the ATP.
                </p>
                <p>
                  <b className="text-ink">10K/15K:</b> a project Job Profile (Forward Deployed Engineering, AI Native SW Engineering, AI/ML Computational Science, Knowledge Engineering, AI LLM Technology Architecture, AI Infrastructure Architecture, AI Value Engineering, AI Solution Engineering, Enterprise AI Value Strategy), a 10K/15K justification or, for candidates, a P10k/P15k candidate pool.
                  <b className="text-ink"> ExTeam:</b> Management Level 5-Associate Director, 6-Senior Manager and 7-Manager.
                </p>
                <p>
                  <b className="text-ink">ATP, attrition and last year&apos;s hires</b> are not in the Recruiting file: they come from the ATP export of the HC Plan, by Org Unit L1-L3, country and quarter. ATP = Organic Joiners of FY27 (the hires to recruit; the inorganic ones are acquisitions), attrition = voluntary + involuntary, last year&apos;s hires = Organic Joiners of FY26. They are cut by unit, country and quarter only.</p>
                <p>
                  Checks of this file: {n(v.checks.rows)} rows read; {n(v.checks.hired_outside_year)} joiners or committed accepts start outside FY27 and are left out; {n(v.checks.open_no_date)} open requisitions have no start date and {n(v.checks.open_before_year)} start before FY27 (left out).
                </p>
              </div>
            </Section>
          </>
        );
      }}
    </Async>
  );
}

/** Covered / ATP and pending-after-demand matrices, by unit and quarter. */
function CoverMatrix({ title, v, kind }: { title: string; v: PartnersView; kind: "cover" | "pending" }) {
  const cell = (atp: number | null, cov: number, open: number): [string, Tone] => {
    if (kind === "cover") return atp ? [`${n(cov)} / ${n(atp)} (${pctOf(cov, atp)})`, null] : [cov > 0 ? `${n(cov)} / 0` : "—", null];
    if (atp === null) return ["—", null];
    const x = atp - cov - open;
    return [n(x), x < -0.05 ? "neg" : x > 0.05 ? "pos" : null];
  };
  return (
    <ScrollX className="rounded-2xl border border-hairline bg-surface shadow-card">
      <table className="w-full border-collapse text-body" style={{ minWidth: 520 }}>
        <caption className="px-3 pt-3 text-left text-caption font-semibold text-muted">{title}</caption>
        <thead>
          <tr>
            <th scope="col" className="sticky left-0 z-10 border-b border-hairline bg-sunken px-3 py-2 text-left text-caption font-semibold text-muted">
              Org Unit L3
            </th>
            {["Q1", "Q2", "Q3", "Q4", "FY27"].map((q) => (
              <th key={q} scope="col" className="border-b border-hairline bg-sunken px-3 py-2 text-right text-caption font-semibold text-muted">
                {q}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {v.coverage.map((r) => (
            <tr key={r.unit} className="hover:bg-canvas">
              <td className="sticky left-0 z-10 whitespace-nowrap border-b border-hairline bg-surface px-3 py-2 text-left">{r.unit}</td>
              {[...r.cells.map((c) => cell(c.atp, c.covered, c.open)), cell(r.atp, r.covered, r.open)].map(([t, tn], i) => (
                <td key={i} className={`num whitespace-nowrap border-b border-hairline px-3 py-2 text-right ${tn ? TONE[tn] : ""}`}>
                  {t}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollX>
  );
}

/** One unit by Org Unit L4 and by skill (the ATP only exists for the whole unit). */
function Detail({ v, unit, l4, skill }: { v: PartnersView; unit: string; l4: PartnerDetailRow[]; skill: PartnerDetailRow[] }) {
  const total = v.by_unit.total;
  const toRows = (rs: PartnerDetailRow[]): Row[] => rs.map((r) => ({ ...r }));
  const split = (rs: PartnerDetailRow[]) => rs.slice(0, 15).map((r) => ({ label: r.label, open: r.o, covered: cover(r) }));
  return (
    <>
      <Section title={`${unit} by Org Unit L4`}>
        <div className="space-y-4">
          <SplitChart title={`${unit} by Org Unit L4: open demand and joiners + CA`} rows={split(l4)} />
          <FigTable caption="By Org Unit L4" first="Org Unit L4" groups={SPLIT_GROUPS} rows={toRows(l4)} total={{ ...total, label: `Total ${unit}` }} />
          <FigTable caption="Entry vs Expert by Org Unit L4" first="Org Unit L4" groups={entryGroups()} rows={toRows(l4)} total={{ ...total, label: `Total ${unit}` }} />
          <p className="text-caption text-muted">The top 15 are drawn; the tables list all of them. The ATP exists only for the whole unit, not by Org Unit L4 or skill.</p>
        </div>
      </Section>
      <Section title={`${unit} by skill`}>
        <div className="space-y-4">
          <SplitChart title={`${unit} by skill: open demand and joiners + CA`} rows={split(skill)} />
          <FigTable caption="By skill" first="Skill" groups={SPLIT_GROUPS} rows={toRows(skill)} total={{ ...total, label: `Total ${unit}` }} />
        </div>
      </Section>
    </>
  );
}
