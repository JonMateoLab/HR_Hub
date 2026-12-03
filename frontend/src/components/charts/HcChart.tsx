"use client";

import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { n0 } from "@/lib/hcplan";
import type { PeriodPoint } from "@/lib/hcplan";

// Hex twins of the design tokens (SVG attributes do not resolve rgb(var(--x)) everywhere), same as EvolutionChart.
const INK = "#1A1A1A";
const MUTED = "#66666F";
const HAIRLINE = "#ECECEA";
const ACCENT = "#5E46B4";
const ACCENT_SOFT = "#F3F1FA";
const POSITIVE = "#5E46B4"; // joiners: the dark shade
const NEGATIVE = "#9A8CD6"; // exits: the light shade

const tooltipStyle = { border: `1px solid ${HAIRLINE}`, borderRadius: 8, fontSize: 12, color: INK };
const axis = { fill: MUTED, fontSize: 12 };

/** Where the plan starts: the first period that is not an actual (the shaded area), or null when everything is actual. */
function planFrom(points: PeriodPoint[]): string | null {
  return points.find((p) => !p.actual)?.label ?? null;
}

/**
 * Headcount at the end of each period. Solid up to the last actual, dashed from there (the plan), over a soft band.
 * A text table with the same figures is always rendered for assistive tech.
 */
export function HeadcountChart({ points, title, height = 280 }: { points: PeriodPoint[]; title: string; height?: number }) {
  const firstPlan = planFrom(points);
  const lastActual = [...points].reverse().find((p) => p.actual)?.label ?? null;
  const data = points.map((p) => ({
    label: p.label,
    actual: p.actual || p.label === lastActual ? p.end : null,
    plan: !p.actual || p.label === lastActual ? p.end : null,
  }));
  const values = points.map((p) => p.end);
  const lo = Math.floor((Math.min(...values) * 0.97) / 100) * 100;
  const hi = Math.ceil((Math.max(...values) * 1.02) / 100) * 100;
  const last = points[points.length - 1]?.label;
  return (
    <figure className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="sr-only">{title}</figcaption>
      <div style={{ height }} aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={HAIRLINE} />
            {firstPlan && last ? <ReferenceArea x1={firstPlan} x2={last} fill={ACCENT_SOFT} fillOpacity={0.9} ifOverflow="extendDomain" /> : null}
            <XAxis dataKey="label" interval={0} tickFormatter={(l: string) => l.split(" ")[0] ?? l} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
            <YAxis domain={[lo, hi]} tickFormatter={(v: number) => n0(v)} tick={axis} tickLine={false} axisLine={false} width={56} />
            <Tooltip formatter={(v, name) => [n0(Number(v)), String(name)]} contentStyle={tooltipStyle} />
            <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
            <Line type="monotone" dataKey="actual" name="Actual" stroke={ACCENT} strokeWidth={2.25} dot={{ r: 3 }} connectNulls isAnimationActive={false} />
            <Line type="monotone" dataKey="plan" name="Plan" stroke={ACCENT} strokeWidth={2.25} strokeDasharray="5 4" dot={{ r: 3, fill: "#fff" }} connectNulls isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <FigureTable title={title} points={points} cols={[{ h: "End headcount", v: (p) => p.end }]} />
    </figure>
  );
}

/** Joiners against exits in each period (bars side by side). */
export function FlowChart({ points, title, height = 260 }: { points: PeriodPoint[]; title: string; height?: number }) {
  const data = points.map((p) => ({ label: p.label, joiners: p.tot_j, exits: p.tot_a }));
  const firstPlan = planFrom(points);
  const last = points[points.length - 1]?.label;
  return (
    <figure className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="sr-only">{title}</figcaption>
      <div style={{ height }} aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }} barGap={2}>
            <CartesianGrid vertical={false} stroke={HAIRLINE} />
            {firstPlan && last ? <ReferenceArea x1={firstPlan} x2={last} fill={ACCENT_SOFT} fillOpacity={0.9} /> : null}
            <XAxis dataKey="label" interval={0} tickFormatter={(l: string) => l.split(" ")[0] ?? l} tick={axis} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
            <YAxis tickFormatter={(v: number) => n0(v)} tick={axis} tickLine={false} axisLine={false} width={56} />
            <Tooltip formatter={(v, name) => [n0(Number(v)), String(name)]} contentStyle={tooltipStyle} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
            <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
            <Bar dataKey="joiners" name="Joiners" fill={POSITIVE} radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="exits" name="Exits" fill={NEGATIVE} radius={[3, 3, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <FigureTable
        title={title}
        points={points}
        cols={[
          { h: "Joiners", v: (p) => p.tot_j },
          { h: "Exits", v: (p) => p.tot_a },
        ]}
      />
    </figure>
  );
}

function FigureTable({ title, points, cols }: { title: string; points: PeriodPoint[]; cols: { h: string; v: (p: PeriodPoint) => number }[] }) {
  return (
    <table className="sr-only">
      <caption>{title}</caption>
      <thead>
        <tr>
          <th scope="col">Period</th>
          <th scope="col">Type</th>
          {cols.map((c) => (
            <th key={c.h} scope="col">
              {c.h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {points.map((p) => (
          <tr key={p.label}>
            <th scope="row">{p.label}</th>
            <td>{p.actual ? "Actual" : "Plan"}</td>
            {cols.map((c) => (
              <td key={c.h}>{n0(c.v(p))}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
