"use client";

import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { n0 } from "@/lib/hcplan";
import { CHART, TA } from "@/lib/chart-colors";
import type { FilledPoint, PosRow, TrendPoint } from "@/lib/talent";

// Hex twins of the design tokens (SVG attributes do not resolve rgb(var(--x)) everywhere), as in HcChart.
const INK = "#1A1A1A";
const MUTED = "#66666F";
const HAIRLINE = "#ECECEA";
const ACCENT = TA.open;
const POSITIVE = TA.filled; // joiners and filled

const tooltipStyle = { border: `1px solid ${HAIRLINE}`, borderRadius: 8, fontSize: 12, color: INK };
const axis = { fill: MUTED, fontSize: 12 };

function Frame({ title, height, children, table }: { title: string; height: number; children: React.ReactElement; table: React.ReactNode }) {
  return (
    <figure className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="sr-only">{title}</figcaption>
      <div style={{ height }} aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          {children}
        </ResponsiveContainer>
      </div>
      {table}
    </figure>
  );
}

/** Joiners and committed accepts by the month of their start date, with the total as a line. */
export function FilledByMonthChart({ points, title, height = 300 }: { points: FilledPoint[]; title: string; height?: number }) {
  return (
    <Frame
      title={title}
      height={height}
      table={
        <table className="sr-only">
          <caption>{title}</caption>
          <thead>
            <tr>
              <th scope="col">Start month</th>
              <th scope="col">Joiners</th>
              <th scope="col">Committed accept</th>
              <th scope="col">Total</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.key}>
                <th scope="row">{p.label}</th>
                <td>{n0(p.joiners)}</td>
                <td>{n0(p.committed)}</td>
                <td>{n0(p.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <ComposedChart data={points} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={HAIRLINE} />
        <XAxis dataKey="label" interval="preserveStartEnd" minTickGap={14} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
        <YAxis tickFormatter={(v: number) => n0(v)} tick={axis} tickLine={false} axisLine={false} width={48} />
        <Tooltip formatter={(v, name) => [n0(Number(v)), String(name)]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
        <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
        <Bar dataKey="joiners" name="Joiners" stackId="f" fill={POSITIVE} isAnimationActive={false} />
        <Bar dataKey="committed" name="Committed accept" stackId="f" fill={TA.committed} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        <Line type="monotone" dataKey="total" name="Total" stroke={INK} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
      </ComposedChart>
    </Frame>
  );
}

/** Open positions, filled positions and candidates in process at each monthly file. */
export function TaTrendChart({ points, title, height = 240 }: { points: TrendPoint[]; title: string; height?: number }) {
  return (
    <Frame
      title={title}
      height={height}
      table={
        <table className="sr-only">
          <caption>{title}</caption>
          <thead>
            <tr>
              <th scope="col">Month</th>
              <th scope="col">Open</th>
              <th scope="col">Filled</th>
              <th scope="col">In process</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.month}>
                <th scope="row">{p.label}</th>
                <td>{n0(p.open)}</td>
                <td>{n0(p.filled)}</td>
                <td>{n0(p.in_process)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <LineChart data={points} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={HAIRLINE} />
        <XAxis dataKey="label" interval={0} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
        <YAxis tickFormatter={(v: number) => n0(v)} tick={axis} tickLine={false} axisLine={false} width={56} domain={[0, "auto"]} />
        <Tooltip formatter={(v, name) => [n0(Number(v)), String(name)]} contentStyle={tooltipStyle} />
        <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
        <Line type="monotone" dataKey="open" name="Open positions" stroke={ACCENT} strokeWidth={2.25} dot={{ r: 4 }} isAnimationActive={false} />
        <Line type="monotone" dataKey="filled" name="Filled positions" stroke={POSITIVE} strokeWidth={2.25} dot={{ r: 4 }} isAnimationActive={false} />
        <Line type="monotone" dataKey="in_process" name="Candidates in process" stroke={CHART.mid} strokeWidth={2.25} dot={{ r: 4 }} isAnimationActive={false} />
      </LineChart>
    </Frame>
  );
}

const STACK = { open: TA.open, frozen: TA.frozen, canceled: TA.canceled, filled: TA.filled };

/** Positions of each Org Unit L3 split into open, frozen, canceled and filled (bars side by side, one row per unit). */
export function PositionsByUnitChart({ rows, title, height }: { rows: PosRow[]; title: string; height?: number }) {
  const h = height ?? Math.max(220, rows.length * 34 + 70);
  return (
    <Frame
      title={title}
      height={h}
      table={
        <table className="sr-only">
          <caption>{title}</caption>
          <thead>
            <tr>
              <th scope="col">Unit</th>
              <th scope="col">Open</th>
              <th scope="col">Frozen</th>
              <th scope="col">Canceled</th>
              <th scope="col">Filled</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                <td>{n0(r.open)}</td>
                <td>{n0(r.frozen)}</td>
                <td>{n0(r.canceled)}</td>
                <td>{n0(r.filled)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 0 }} barCategoryGap={6}>
        <CartesianGrid horizontal={false} stroke={HAIRLINE} />
        <XAxis type="number" tickFormatter={(v: number) => n0(v)} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
        <YAxis type="category" dataKey="label" width={150} tick={{ ...axis, fontSize: 11 }} tickLine={false} axisLine={false} tickFormatter={(l: string) => (l.length > 22 ? `${l.slice(0, 21)}…` : l)} />
        <Tooltip formatter={(v, name) => [n0(Number(v)), String(name)]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
        <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
        <Bar dataKey="open" name="Open" stackId="p" fill={STACK.open} isAnimationActive={false} />
        <Bar dataKey="frozen" name="Frozen" stackId="p" fill={STACK.frozen} isAnimationActive={false} />
        <Bar dataKey="canceled" name="Canceled" stackId="p" fill={STACK.canceled} isAnimationActive={false} />
        <Bar dataKey="filled" name="Filled" stackId="p" fill={STACK.filled} radius={[0, 3, 3, 0]} isAnimationActive={false} />
      </BarChart>
    </Frame>
  );
}

export interface FunnelStep {
  label: string;
  value: number;
  /** Share of the step before it (the first step has none). */
  of_prev: number | null;
}

/** The candidate funnel: from all the candidates to the joiners, each step against the one before. */
export function FunnelChart({ steps, title, height = 260 }: { steps: FunnelStep[]; title: string; height?: number }) {
  const colors = [CHART.dark, CHART.mid, CHART.light, CHART.pale];
  return (
    <Frame
      title={title}
      height={height}
      table={
        <table className="sr-only">
          <caption>{title}</caption>
          <thead>
            <tr>
              <th scope="col">Step</th>
              <th scope="col">Candidates</th>
              <th scope="col">Of the previous step</th>
            </tr>
          </thead>
          <tbody>
            {steps.map((s) => (
              <tr key={s.label}>
                <th scope="row">{s.label}</th>
                <td>{n0(s.value)}</td>
                <td>{s.of_prev == null ? "" : `${(s.of_prev * 100).toFixed(1)} %`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <BarChart data={steps} layout="vertical" margin={{ top: 4, right: 72, bottom: 0, left: 0 }} barCategoryGap={10}>
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="label" width={130} tick={axis} tickLine={false} axisLine={false} />
        <Tooltip formatter={(v) => [n0(Number(v)), "Candidates"]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
        <Bar
          dataKey="value"
          radius={[0, 4, 4, 0]}
          isAnimationActive={false}
          label={{ position: "right", fill: INK, fontSize: 12, formatter: (v: unknown) => n0(Number(v)) }}
        >
          {steps.map((s, i) => (
            <Cell key={s.label} fill={colors[i % colors.length] ?? ACCENT} />
          ))}
        </Bar>
      </BarChart>
    </Frame>
  );
}

// ---- Partners sheet -----------------------------------------------------------------------------------------------------
const f1 = (v: number) => (Math.abs(v - Math.round(v)) < 0.05 ? n0(Math.round(v)) : v.toFixed(1).replace(".", ","));

function PartnersTable({ title, head, rows }: { title: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="sr-only">
      <caption>{title}</caption>
      <thead>
        <tr>
          {head.map((h, i) => (
            <th key={`${h}${i}`} scope="col">
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={String(r[0])}>
            {r.map((c, i) =>
              i === 0 ? (
                <th key={i} scope="row">
                  {c}
                </th>
              ) : (
                <td key={i}>{typeof c === "number" ? f1(c) : c}</td>
              ),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const SHORT: Record<string, string> = { "Industry and Enterprise": "I&E", "Supply Chain and Engineering": "SC&E", "Client Groups": "Client Groups" };

export interface CoverPoint {
  label: string;
  joiners: number;
  committed: number;
  open: number;
  atp: number | null;
}

/** Joiners, committed accepts and open demand stacked, against the ATP (a line, or a bar of its own beside them). */
export function CoverageChart({ points, title, height = 300, atpAsBar = false }: { points: CoverPoint[]; title: string; height?: number; atpAsBar?: boolean }) {
  return (
    <Frame
      title={title}
      height={height}
      table={<PartnersTable title={title} head={["", "ATP", "Joiners", "Committed accept", "Open demand"]} rows={points.map((p) => [p.label, p.atp ?? 0, p.joiners, p.committed, p.open])} />}
    >
      <ComposedChart data={points} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={HAIRLINE} />
        <XAxis dataKey="label" tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} interval={0} tickFormatter={(l: string) => SHORT[l] ?? l} />
        <YAxis tickFormatter={(v: number) => f1(v)} tick={axis} tickLine={false} axisLine={false} width={48} />
        <Tooltip formatter={(v, name) => [f1(Number(v)), String(name)]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
        <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
        {atpAsBar ? <Bar dataKey="atp" name="ATP" stackId="a" fill={TA.plan} isAnimationActive={false} /> : null}
        <Bar dataKey="joiners" name="Joiners" stackId="b" fill={POSITIVE} isAnimationActive={false} />
        <Bar dataKey="committed" name="Committed accept" stackId="b" fill={TA.committed} isAnimationActive={false} />
        <Bar dataKey="open" name="Open demand" stackId="b" fill={TA.open} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        {atpAsBar ? null : <Line type="monotone" dataKey="atp" name="ATP" stroke={INK} strokeWidth={2.25} dot={{ r: 4 }} isAnimationActive={false} />}
      </ComposedChart>
    </Frame>
  );
}

export interface MixPoint {
  label: string;
  E: number;
  A: number;
  X: number;
}

/** Entry Level, Apprentice and Expert (Experienced) stacked, one bar per row. */
export function EntryChart({ rows, title, height }: { rows: MixPoint[]; title: string; height?: number }) {
  const h = height ?? Math.max(200, rows.length * 34 + 70);
  return (
    <Frame title={title} height={h} table={<PartnersTable title={title} head={["", "Entry Level", "Apprentice", "Expert"]} rows={rows.map((r) => [r.label, r.E, r.A, r.X])} />}>
      <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 0 }} barCategoryGap={6}>
        <CartesianGrid horizontal={false} stroke={HAIRLINE} />
        <XAxis type="number" tickFormatter={(v: number) => f1(v)} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
        <YAxis type="category" dataKey="label" width={130} tick={{ ...axis, fontSize: 11 }} tickLine={false} axisLine={false} tickFormatter={(l: string) => (l.length > 20 ? `${l.slice(0, 19)}…` : l)} />
        <Tooltip formatter={(v, name) => [f1(Number(v)), String(name)]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
        <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
        <Bar dataKey="E" name="Entry Level" stackId="m" fill={ACCENT} isAnimationActive={false} />
        <Bar dataKey="A" name="Apprentice" stackId="m" fill={CHART.light} isAnimationActive={false} />
        <Bar dataKey="X" name="Expert" stackId="m" fill={CHART.pale} radius={[0, 3, 3, 0]} isAnimationActive={false} />
      </BarChart>
    </Frame>
  );
}

export interface SplitPoint {
  label: string;
  open: number;
  covered: number;
}

/** Open demand and joiners + committed accepts, side by side, per row (an Org Unit L4 or a skill). */
export function SplitChart({ rows, title, height }: { rows: SplitPoint[]; title: string; height?: number }) {
  const h = height ?? Math.max(220, rows.length * 30 + 80);
  return (
    <Frame title={title} height={h} table={<PartnersTable title={title} head={["", "Open demand", "Joiners + CA"]} rows={rows.map((r) => [r.label, r.open, r.covered])} />}>
      <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 0 }} barCategoryGap={6}>
        <CartesianGrid horizontal={false} stroke={HAIRLINE} />
        <XAxis type="number" tickFormatter={(v: number) => f1(v)} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
        <YAxis type="category" dataKey="label" width={170} tick={{ ...axis, fontSize: 11 }} tickLine={false} axisLine={false} tickFormatter={(l: string) => (l.length > 26 ? `${l.slice(0, 25)}…` : l)} />
        <Tooltip formatter={(v, name) => [f1(Number(v)), String(name)]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
        <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
        <Bar dataKey="open" name="Open demand" fill={ACCENT} radius={[0, 3, 3, 0]} isAnimationActive={false} />
        <Bar dataKey="covered" name="Joiners + CA" fill={POSITIVE} radius={[0, 3, 3, 0]} isAnimationActive={false} />
      </BarChart>
    </Frame>
  );
}
