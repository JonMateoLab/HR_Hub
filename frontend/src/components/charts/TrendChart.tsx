"use client";

import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { pct, shortDate } from "@/lib/format";
import type { ReportPoint } from "@/lib/types";

// Hex twins of the design tokens (SVG attributes do not resolve rgb(var(--x)) everywhere); the categories use the hours bar's colours.
const MUTED = "#66666F";
const HAIRLINE = "#ECECEA";
const INK = "#1A1A1A";

interface Line {
  key: "chg" | "BD" | "M&O" | "MD&I" | "S&U" | "PD&R";
  label: string;
  color: string;
  /** Chargeability reads on the left axis (about 80-90 %); the non-chargeable categories on the right one (a few %). */
  axis: "left" | "right";
}
/** The lines you can add to or remove from the chart, in the order of the chips. */
export const TREND_LINES: Line[] = [
  { key: "chg", label: "Chargeability", color: "#5E46B4", axis: "left" },
  { key: "BD", label: "BD", color: "#2E2166", axis: "right" },
  { key: "M&O", label: "M&O", color: "#9A8CD6", axis: "right" },
  { key: "MD&I", label: "MD&I", color: "#7C6BC9", axis: "right" },
  { key: "S&U", label: "S&U", color: "#71717A", axis: "right" },
  { key: "PD&R", label: "PD&R", color: "#A8A8B3", axis: "right" },
];

type Row = { as_of: string; goal: number | null } & Partial<Record<Line["key"], number | null>>;

/**
 * The trend by cut with chips to add or remove each line, like the services chart of the Evolution sheet: Chargeability (with its
 * target, dashed) and the five non-chargeable categories BD, M&O, MD&I, S&U and PD&R. Categories share a second axis on the right.
 * A text table with every plotted figure is always rendered for assistive tech.
 */
export function TrendChart({ points, title, height = 320 }: { points: ReportPoint[]; title: string; height?: number }) {
  const [selected, setSelected] = useState<Line["key"][]>(["chg"]);
  const on = (k: Line["key"]) => selected.includes(k);
  const toggle = (k: Line["key"]) => setSelected((cur) => (cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k]));
  const data: Row[] = points.map((p) => ({
    as_of: p.as_of,
    goal: p.goal,
    chg: p.chg,
    BD: p.categories?.BD ?? null,
    "M&O": p.categories?.["M&O"] ?? null,
    "MD&I": p.categories?.["MD&I"] ?? null,
    "S&U": p.categories?.["S&U"] ?? null,
    "PD&R": p.categories?.["PD&R"] ?? null,
  }));
  const num = (v: unknown): v is number => typeof v === "number";
  const left = data.flatMap((d) => (on("chg") ? [d.chg, d.goal] : [])).filter(num);
  const right = data.flatMap((d) => TREND_LINES.filter((l) => l.axis === "right" && on(l.key)).map((l) => d[l.key])).filter(num);
  const lo = left.length ? Math.floor((Math.min(...left) - 0.01) * 100) / 100 : 0;
  const hi = left.length ? Math.ceil((Math.max(...left) + 0.01) * 100) / 100 : 1;
  const rHi = right.length ? Math.max(Math.ceil((Math.max(...right) + 0.005) * 200) / 200, 0.02) : 0.1;
  const plotted = TREND_LINES.filter((l) => on(l.key));
  return (
    <div>
      <fieldset className="mb-4">
        <legend className="mb-2 text-caption text-muted">Lines in the chart</legend>
        <div className="flex flex-wrap gap-2">
          {TREND_LINES.map((l) => {
            const checked = on(l.key);
            return (
              <label
                key={l.key}
                className={`inline-flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1 text-body ${checked ? "border-ink/40 bg-surface text-ink" : "border-hairline bg-canvas text-muted"}`}
              >
                <input type="checkbox" checked={checked} onChange={() => toggle(l.key)} className="size-3.5 accent-[#5E46B4]" />
                {checked ? <span aria-hidden="true" className="inline-block size-2 rounded-sm" style={{ background: l.color }} /> : null}
                {l.label}
              </label>
            );
          })}
        </div>
      </fieldset>
      {plotted.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-border bg-surface px-6 py-5 text-body text-muted">Choose at least one line.</p>
      ) : (
        <figure data-testid="trend-chart" className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
          <figcaption className="sr-only">{title}</figcaption>
          <div style={{ height }} aria-hidden="true">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke={HAIRLINE} />
                <XAxis dataKey="as_of" tickFormatter={shortDate} tick={{ fill: MUTED, fontSize: 12 }} tickLine={false} axisLine={{ stroke: HAIRLINE }} />
                <YAxis
                  yAxisId="left"
                  hide={!on("chg")}
                  domain={[lo, hi]}
                  tickFormatter={(v: number) => `${Math.round(v * 100)} %`}
                  tick={{ fill: MUTED, fontSize: 12 }}
                  tickLine={false}
                  axisLine={false}
                  width={48}
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  hide={right.length === 0}
                  domain={[0, rHi]}
                  tickFormatter={(v: number) => `${(v * 100).toFixed(1).replace(".", ",")} %`}
                  tick={{ fill: MUTED, fontSize: 12 }}
                  tickLine={false}
                  axisLine={false}
                  width={52}
                />
                <Tooltip
                  formatter={(v, name) => [typeof v === "number" ? pct(v).text : String(v), String(name)]}
                  labelFormatter={(l) => shortDate(String(l))}
                  contentStyle={{ border: `1px solid ${HAIRLINE}`, borderRadius: 8, fontSize: 12, color: INK }}
                />
                <Legend wrapperStyle={{ fontSize: 12, color: MUTED }} />
                {on("chg") ? (
                  <Line yAxisId="left" type="monotone" dataKey="goal" name="Target" stroke={MUTED} strokeWidth={1.5} strokeDasharray="5 4" dot={false} connectNulls isAnimationActive={false} />
                ) : null}
                {plotted.map((l) => (
                  <Line
                    key={l.key}
                    yAxisId={l.axis}
                    type="monotone"
                    dataKey={l.key}
                    name={l.label}
                    stroke={l.color}
                    strokeWidth={2.25}
                    dot={{ r: 3 }}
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
                <th scope="col">Cut</th>
                {plotted.map((l) => (
                  <th key={l.key} scope="col">
                    {l.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.as_of}>
                  <th scope="row">{d.as_of}</th>
                  {plotted.map((l) => (
                    <td key={l.key}>{num(d[l.key]) ? pct(d[l.key] as number).text : "—"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {right.length > 0 && on("chg") ? <p className="mt-2 text-caption text-muted">Chargeability reads on the left axis; the non-chargeable categories, on the right one.</p> : null}
        </figure>
      )}
    </div>
  );
}
