"use client";

import { Fragment } from "react";
import { Async } from "@/components/ui/Async";
import { ScrollX } from "@/components/ui/ScrollX";
import { fte, signed } from "@/lib/format";
import type {
  FullYearView,
  FyMetrics,
  SegmentRow,
  SegmentsView,
  VarBlock,
  VarRow,
} from "@/lib/hcplan";
import { useHcFilters } from "@/lib/hcfilters";
import { useApi } from "@/lib/use-api";

type Block = "commitment" | "current" | "gap";
type Tone = "neg" | "pos" | null;
type Cell = [string, Tone];

const n = (x: number | null | undefined) =>
  x === null || x === undefined ? "—" : fte(x).text;
const pctOrg = (x: number | null | undefined) =>
  x === null || x === undefined
    ? "—"
    : `${signed(x, 1).text.replace(/^\+/, "")} %`;
const pp = (x: number | null | undefined) =>
  x === null || x === undefined ? "—" : `${signed(x, 1).text} pp`;
const sg = (x: number | null | undefined) =>
  x === null || x === undefined ? "—" : signed(x, 0).text;
const tone = (x: number | null | undefined): Tone =>
  x === null || x === undefined || x === 0 ? null : x < 0 ? "neg" : "pos";

const GROUP_STYLE: Record<Block, string> = {
  commitment: "bg-accent text-on-accent",
  current: "bg-ink text-surface",
  gap: "bg-sunken text-ink",
};
const GROUP_NAME: Record<Block, string> = {
  commitment: "Commitment",
  current: "Current",
  gap: "GAP (Current − Commitment)",
};
const SUB: Record<Block, string[]> = {
  commitment: ["Hires", "Voluntary", "Involuntary", "% Org."],
  current: ["Hires", "Voluntary", "Involuntary", "% Org."],
  gap: ["Hires", "Voluntary", "Involuntary", "% Org."],
};
const TONE_CLASS = { neg: "text-negative", pos: "text-positive" } as const;

/** The cells of one block of a row: the same numbers as the dashboard, signs and colours included. */
function cells(b: Block, r: VarRow): Cell[] {
  const none: Cell[] = SUB[b].map(() => ["—", null]);
  if (b === "gap") {
    const g = r.gap;
    return g
      ? [
          [sg(g.hires), null],
          [sg(g.voluntary), null],
          [sg(g.involuntary), null],
          [pp(g.pct_org), tone(g.pct_org)],
        ]
      : none;
  }
  const v = r[b];
  return v
    ? [
        [n(v.hires), null],
        [n(v.voluntary), null],
        [n(v.involuntary), null],
        [pctOrg(v.pct_org), tone(v.pct_org)],
      ]
    : none;
}

/**
 * The «Full Year FY27» table of the ATP variations, as in the team's dashboard: commitment, current and gap by group.
 * It is read from the dashboard file, not from the ATP export, and it is cut by group only, so the filters do not apply to it.
 */
/**
 * A row cut by the filters: the dashboard has no figures for it, so both blocks come from the ATP export. Commitment = the full-year
 * plan of FY27 (it equals the dashboard's commitment for every group); Current = the closed part of the year (actuals) plus the inorganic joiners of the month in progress;
 * GAP = Current − Commitment.
 */
function fromExport(r: SegmentRow, group: string): VarRow {
  const blk = (m: FyMetrics): VarBlock => ({
    hires: m.tot_j,
    voluntary: m.vol_a,
    involuntary: m.inv_a,
    pct_org: m.pct_net,
  });
  const commitment = blk(r.cur);
  const current = blk(r.act ?? r.cur);
  return {
    group,
    commitment,
    current,
    gap: {
      hires: current.hires - commitment.hires,
      voluntary: current.voluntary - commitment.voluntary,
      involuntary: current.involuntary - commitment.involuntary,
      pct_org:
        current.pct_org !== null && commitment.pct_org !== null
          ? current.pct_org - commitment.pct_org
          : null,
    },
  };
}

/**
 * The «Full Year FY27» table of the ATP variations, as in the team's dashboard: commitment, current and gap by group.
 * Without filters it is the dashboard table as it is. With filters its rows follow the selection (the groups, or the Org Unit 3 of
 * SPP): a row that is exactly a dashboard group keeps the dashboard figures; with filters every row comes from the ATP export (Commitment = FY27 plan, Current = actuals only).
 */
export function HcVariationsTable() {
  const full = useApi<FullYearView>("/api/hcplan/full-year");
  const { query, any, values } = useHcFilters();
  const seg = useApi<SegmentsView>(any ? "/api/hcplan/segments" : null, query);
  const state = any
    ? {
        ...full,
        loading: full.loading || seg.loading,
        error: full.error ?? seg.error,
        data: full.data && seg.data ? full.data : null,
      }
    : full;
  return (
    <Async state={state} compact>
      {(v) => {
        const blocks: Block[] = ["commitment", "current", "gap"];
        // with filters every row is cut from the ATP export; with an Org Unit 3 chosen, the group is that Org Unit 3
        let all: VarRow[] = [...v.rows, v.total];
        if (any && seg.data) {
          const parts = seg.data.rows.filter((r) => r.key !== "Total");
          all = seg.data.rows.map((r) => {
            const name =
              values.unit && r.key !== "Total" && seg.data?.by !== "unit"
                ? parts.length > 1
                  ? `${values.unit} · ${r.label}`
                  : values.unit
                : r.label;
            return fromExport(r, name);
          });
        }
        const bad = v.checks.filter((c) => !c.ok);
        const unitRows = any && (seg.data?.by === "unit" || !!values.unit);
        const cols = blocks.reduce((a, b) => a + SUB[b].length, 0);
        return (
          <>
            <p className="mb-3 text-caption text-muted">
              Source: {v.file}
              {v.stamp ? ` · ATP export of ${v.stamp}` : ""}. Without filters this is the team&apos;s dashboard table. With filters every row comes from the ATP export, cut as the filters say: Commitment is the FY27 plan for the whole year, Current is the closed part of the year (actuals) plus the inorganic joiners of the month in progress and the GAP is Current − Commitment. With an Org Unit 3 chosen, the group is that Org Unit 3.
            </p>
            {bad.length > 0 ? (
              <p
                role="alert"
                className="mb-3 rounded-md border border-negative/40 bg-negative/10 px-3 py-2 text-body text-negative"
              >
                The total does not equal the sum of its rows for:{" "}
                {bad.map((c) => c.id).join(", ")}. Check the dashboard file.
              </p>
            ) : null}
            <ScrollX className="rounded-2xl border border-hairline bg-surface shadow-card">
              <table
                className="w-full border-collapse text-body"
                style={{ minWidth: `${130 + 76 * cols}px` }}
              >
                <caption className="sr-only">
                  Full Year FY27: commitment, current and gap by group
                </caption>
                <thead>
                  <tr>
                    <th
                      rowSpan={2}
                      scope="col"
                      className="sticky left-0 z-10 border-b border-hairline bg-sunken px-3 py-2 text-left text-caption font-semibold text-muted"
                    >
                      {unitRows ? "Org Unit 3" : "Group"}
                    </th>
                    {blocks.map((b) => (
                      <th
                        key={b}
                        colSpan={SUB[b].length}
                        scope="colgroup"
                        className={`border-l border-surface px-3 py-2 text-center text-caption font-semibold ${GROUP_STYLE[b]}`}
                      >
                        {GROUP_NAME[b]}
                      </th>
                    ))}
                  </tr>
                  <tr>
                    {blocks.map((b) => (
                      <Fragment key={b}>
                        {SUB[b].map((s, i) => (
                          <th
                            key={s}
                            scope="col"
                            className={`whitespace-nowrap border-b border-hairline bg-sunken px-3 py-2 text-right text-caption font-semibold text-muted ${i === 0 ? "border-l border-hairline" : ""}`}
                          >
                            {s}
                          </th>
                        ))}
                      </Fragment>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {all.map((r, k) => {
                    const total = k === all.length - 1;
                    return (
                      <tr
                        key={r.group}
                        className={
                          total ? "bg-sunken font-semibold" : "hover:bg-canvas"
                        }
                      >
                        <td
                          className={`sticky left-0 z-10 whitespace-nowrap px-3 py-2 text-left ${total ? "border-t-2 border-ink/20 bg-sunken" : "border-b border-hairline bg-surface"}`}
                        >
                          {r.group}
                        </td>
                        {blocks.map((b) =>
                          cells(b, r).map(([text, t], i) => (
                            <td
                              key={`${b}${i}`}
                              className={`num whitespace-nowrap px-3 py-2 text-right ${total ? "border-t-2 border-ink/20" : "border-b border-hairline"} ${i === 0 ? "border-l border-hairline" : ""} ${t ? TONE_CLASS[t] : ""}`}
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
          </>
        );
      }}
    </Async>
  );
}
