"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Async } from "@/components/ui/Async";
import { HcVariationsTable } from "./HcVariationsTable";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { ScrollX } from "@/components/ui/ScrollX";
import {
  n0,
  dn0,
  srate,
  type SegmentRow,
  type SegmentsView,
} from "@/lib/hcplan";
import { useHcFilters } from "@/lib/hcfilters";
import { useApi } from "@/lib/use-api";
import { sourceLine } from "./shared";

type Tone = "neg" | "pos" | null;
type Cell = [string, Tone];

const isTotal = (r: SegmentRow) => r.key === "Total";
const tone = (x: number | null | undefined): Tone =>
  x === null || x === undefined || Math.abs(x) < 0.05
    ? null
    : x < 0
      ? "neg"
      : "pos";
const TONE_CLASS = { neg: "text-negative", pos: "text-positive" } as const;

const CURRENT_SUB = ["Hires", "Voluntary", "Involuntary", "% Org."];
const HEADCOUNT_SUB = ["Delta HC", "HC Start", "HC End"];

const currentCells = (r: SegmentRow): Cell[] => [
  [n0(r.cur.tot_j), null],
  [n0(r.cur.vol_a), null],
  [n0(r.cur.inv_a), null],
  [srate(r.cur.pct_net), tone(r.cur.pct_net)],
];
const headcountCells = (r: SegmentRow): Cell[] => [
  [dn0(r.cur.end - r.cur.beg), tone(r.cur.end - r.cur.beg)],
  [n0(r.cur.beg), null],
  [n0(r.cur.end), null],
];

/**
 * The «Current» sheet, in the format of the dashboard's ATP table: a coloured group header, its sub-columns, a pinned first column
 * and a total row; the «+» next to Current shows the hidden headcount columns (delta, start, end). The figures come from the ATP
 * export for the full year, and follow every filter of the left column; the format and the hidden columns stay as filters change.
 */
export function HcCurrentPage() {
  const { query } = useHcFilters(); // segment, Org Unit 2 / 3, Management Level Group and country
  const state = useApi<SegmentsView>("/api/hcplan/segments", query);
  const [showHc, setShowHc] = useState(false);
  // keep the last answer on screen while a new one loads, so the table never blanks (and loses its layout) under the filters
  const [kept, setKept] = useState<SegmentsView | null>(null);
  useEffect(() => {
    if (state.data) setKept(state.data);
  }, [state.data]);
  const s = state.data ?? kept;
  return (
    <>
      <PageHeader
        title="Current"
        subtitle="Full year FY27: the ATP variations of the team dashboard (commitment, current and gap, by group) and, below, the current plan of the ATP export, which follows the filters on the left."
      />
      <Section title="ATP variations · Full Year FY27">
        <HcVariationsTable />
      </Section>
      <Section title="Current plan · follows the filters">
        <p className="mb-3 text-caption text-muted">
          From the ATP export: hires, voluntary and involuntary exits and the
          net change as a % of the organisation, by group. Use the + next to
          Current to show the headcount columns.
        </p>
        {s && !state.error ? render(s) : <Async state={state}>{render}</Async>}
      </Section>
    </>
  );

  function render(v: SegmentsView): ReactNode {
    const total = v.rows.find(isTotal);
    const all = [
      ...v.rows.filter((r) => !isTotal(r)),
      ...(total ? [total] : []),
    ];
    const unit = v.by === "unit";
    const groups = [
      {
        key: "current",
        name: "Current",
        sub: CURRENT_SUB,
        style: "bg-ink text-surface",
        cells: currentCells,
      },
      ...(showHc
        ? [
            {
              key: "hc",
              name: "Headcount",
              sub: HEADCOUNT_SUB,
              style: "bg-accent text-on-accent",
              cells: headcountCells,
            },
          ]
        : []),
    ];
    const cols = groups.reduce((a, g) => a + g.sub.length, 0);
    return (
      <>
        <p className="mb-3 text-caption text-muted">
          {v.meta.fy_label} · {sourceLine(v.meta)}
        </p>
        <ScrollX
          className={`rounded-2xl border border-hairline bg-surface shadow-card ${state.loading ? "opacity-70 transition-opacity" : "transition-opacity"}`}
        >
          <table
            className="w-full border-collapse text-body"
            style={{ minWidth: `${160 + 84 * cols}px` }}
          >
            <caption className="sr-only">{`Current ${v.meta.fy_label} by ${unit ? "Org Unit 3" : "group"}`}</caption>
            <thead>
              <tr>
                <th
                  rowSpan={2}
                  scope="col"
                  className="sticky left-0 z-10 border-b border-hairline bg-sunken px-3 py-2 text-left text-caption font-semibold text-muted"
                >
                  {unit ? "Org Unit 3" : "Group"}
                </th>
                {groups.map((g) => (
                  <th
                    key={g.key}
                    colSpan={g.sub.length}
                    scope="colgroup"
                    className={`border-l border-surface px-3 py-2 text-center text-caption font-semibold ${g.style}`}
                  >
                    {g.key === "current" ? (
                      <button
                        type="button"
                        onClick={() => setShowHc((x) => !x)}
                        aria-expanded={showHc}
                        aria-label={
                          showHc
                            ? "Hide the headcount columns"
                            : "Show the headcount columns"
                        }
                        className="mr-1.5 font-bold"
                      >
                        {showHc ? "−" : "+"}
                      </button>
                    ) : null}
                    {g.name}
                  </th>
                ))}
              </tr>
              <tr>
                {groups.flatMap((g) =>
                  g.sub.map((c, i) => (
                    <th
                      key={`${g.key}${c}`}
                      scope="col"
                      className={`whitespace-nowrap border-b border-hairline bg-sunken px-3 py-2 text-right text-caption font-semibold text-muted ${i === 0 ? "border-l border-hairline" : ""}`}
                    >
                      {c}
                    </th>
                  )),
                )}
              </tr>
            </thead>
            <tbody>
              {all.map((r, k) => {
                const isLast = k === all.length - 1 && isTotal(r);
                return (
                  <tr
                    key={r.key}
                    className={
                      isLast ? "bg-sunken font-semibold" : "hover:bg-canvas"
                    }
                  >
                    <td
                      className={`sticky left-0 z-10 whitespace-nowrap px-3 py-2 text-left ${isLast ? "border-t-2 border-ink/20 bg-sunken" : "border-b border-hairline bg-surface"}`}
                    >
                      {r.label}
                    </td>
                    {groups.flatMap((g) =>
                      g.cells(r).map(([text, t], i) => (
                        <td
                          key={`${g.key}${i}`}
                          className={`num whitespace-nowrap px-3 py-2 text-right ${isLast ? "border-t-2 border-ink/20" : "border-b border-hairline"} ${i === 0 ? "border-l border-hairline" : ""} ${t ? TONE_CLASS[t] : ""}`}
                        >
                          {text}
                        </td>
                      )),
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </ScrollX>
        <p className="mt-2 text-caption text-muted">
          Hires are organic plus inorganic joiners; exits are voluntary plus
          involuntary. % Org. is (hires − exits) as a percentage of the
          headcount at the start of the year; Delta HC is end minus start.
          {unit
            ? " SPP (the MU) by Org Unit 3; hidden units are not listed but are inside the Total."
            : " Total is the sum of the five segments; ACN Construct (Boslan) is a line inside the MU, so it is not added again."}
        </p>
      </>
    );
  }
}
