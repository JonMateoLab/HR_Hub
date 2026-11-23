"use client";

import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { pct, shortDate } from "@/lib/format";

// Hex twins of the design tokens: SVG presentation attributes do not resolve rgb(var(--x)) everywhere.
const INK = "#1A1A1A";
const MUTED = "#66666F";
const HAIRLINE = "#ECECEA";
export const SERIES_COLORS = ["#5E46B4", "#47708C", "#96845C", "#78649A", "#71717A", "#BA3C34", "#0F7A56"];

export interface Series {
  key: string;
  label: string;
  /** Dashed reference line (the goal). */
  dashed?: boolean;
  color?: string;
}

/**
 * Chargeability by cut. One row per cut, one column per series (value 0-1). Always comes with a text table for
 * assistive tech: a chart alone is not an accessible way to read figures.
 */
export function EvolutionChart({ data, series, height = 280, title }: { data: Record<string, number | string | null>[]; series: Series[]; height?: number; title: string }) {
  const values = data.flatMap((d) => series.map((s) => d[s.key]).filter((v): v is number => typeof v === "number"));
  const lo = values.length ? Math.floor((Math.min(...values) - 0.01) * 100) / 100 : 0;
  const hi = values.length ? Math.ceil((Math.max(...values) + 0.01) * 100) / 100 : 1;
  return (
    <figure data-testid="evolution-chart" className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="sr-only">{title}</figcaption>
      <div style={{ height }} aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={HAIRLINE} />
            <XAxis dataKey="as_of" tickFormatter={shortDate} tick={{ fill: MUTED, fontSize: 12 }} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
            <YAxis
              domain={[lo, hi]}
              tickFormatter={(v: number) => `${Math.round(v * 100)} %`}
              tick={{ fill: MUTED, fontSize: 12 }}
              tickLine={false}
              axisLine={false}
              width={48}
            />
            <Tooltip
              formatter={(v, name) => [typeof v === "number" ? pct(v).text : String(v), String(name)]}
              labelFormatter={(l) => shortDate(String(l))}
              contentStyle={{ border: `1px solid ${HAIRLINE}`, borderRadius: 8, fontSize: 12, color: INK }}
            />
            {series.length > 1 || series.some((s) => s.dashed) ? <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} /> : null}
            {series.map((s, i) => (
              <Line
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={s.color ?? SERIES_COLORS[i % SERIES_COLORS.length]}
                strokeWidth={s.dashed ? 1.5 : 2.25}
                strokeDasharray={s.dashed ? "5 4" : undefined}
                dot={s.dashed ? false : { r: 3 }}
                connectNulls
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <table className="sr-only">
        <caption>{title}</caption>
        <thead>
          <tr>
            <th scope="col">Corte</th>
            {series.map((s) => (
              <th key={s.key} scope="col">
                {s.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((d) => (
            <tr key={String(d.as_of)}>
              <th scope="row">{String(d.as_of)}</th>
              {series.map((s) => (
                <td key={s.key}>{typeof d[s.key] === "number" ? pct(d[s.key] as number).text : "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
