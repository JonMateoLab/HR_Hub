/** Wire types and small formatters of the HC Plan (GET /api/hcplan/*). Mirrors backend/app/hcplan/engine.py. */
import { fte, isNum, signed } from "./format";

export interface FyMetrics {
  beg: number;
  end: number;
  org_j: number;
  inorg_j: number;
  tot_j: number;
  vol_a: number;
  inv_a: number;
  tot_a: number;
  promos: number;
  /** Rates are percentages (18,0 means 18,0 %), null when there is no base. */
  pct_org: number | null;
  /** Net change (all joiners minus exits) as a % of the start: the «% Org.» of the Current sheet. */
  pct_net: number | null;
  pct_inorg: number | null;
  attr_rate: number | null;
  vol_rate: number | null;
  inv_rate: number | null;
  promo_rate: number | null;
}

export interface HcMeta {
  file: string;
  as_of: string;
  fy: number;
  fy_label: string;
  prior_fy: number;
  prior_label: string;
  actuals_through: string | null;
  periods: { label: string; kind: "month" | "quarter"; q: number; actual: boolean }[];
}

export interface SegmentRow {
  key: string;
  label: string;
  cur: FyMetrics;
  prior: FyMetrics;
  /** The part of the year already closed (actual periods only, no forecast), for the same cut. */
  act?: FyMetrics;
  /** A line that lives inside another segment (ACN Construct (Boslan) in the MU): shown, but not added to the Total. */
  memo?: boolean;
}

/** What the Org Unit 2 and Org Unit 3 filters offer. */
export interface OrgOptions {
  l2: string[];
  /** Org Unit 3 inside each Org Unit 2 (the Total). */
  l3: Record<string, string[]>;
  /** Inside each segment: its Org Unit 2 and the Org Unit 3 it can be narrowed to (the filters cross with the segment). */
  segments: Record<string, { l2: string; l3: string[] }>;
  /** Management Level Groups, most senior first. */
  levels: string[];
}
export interface SegmentsView {
  meta: HcMeta;
  /** What the rows are: the segments, or the Org Unit 3 of the MU (SPP). */
  by?: "segment" | "unit";
  rows: SegmentRow[];
}

export interface InvoluntaryRow {
  label: string;
  q: number[];
  q_actual: boolean[];
  cur: number;
  prior: number;
  total?: boolean;
}
export interface InvoluntaryView {
  meta: HcMeta;
  rows: InvoluntaryRow[];
}

export interface PeriodPoint {
  label: string;
  kind: "month" | "quarter";
  q: number;
  actual: boolean;
  beg: number;
  end: number;
  org_j: number;
  inorg_j: number;
  vol_a: number;
  inv_a: number;
  promos: number;
  tot_j: number;
  tot_a: number;
  net: number;
}
export interface EvolutionView {
  meta: HcMeta;
  segment: string;
  label: string;
  points: PeriodPoint[];
  prior_points: PeriodPoint[];
  /** Org Unit L3 names of the MU (only when the segment is the MU): what the unit filter offers. */
  units: string[];
}

export interface DimensionRow {
  label: string;
  key: string;
  cur: FyMetrics;
  prior: FyMetrics;
  /** Org Unit L3 rows only: the same figures by management level (level group). */
  children?: DimensionRow[];
}
export interface DimensionView {
  meta: HcMeta;
  dimension: "unit" | "level" | "country";
  rows: DimensionRow[];
  total: { label: string; cur: FyMetrics; prior: FyMetrics };
}

// ---- formatting (Spanish, like the rest of the portal) -------------------------------------------------------------
export const n0 = (x: number | null | undefined) => fte(x).text;
export const dn0 = (x: number | null | undefined) => signed(x, 0).text;
/** A percentage that is already ×100: «18,0 %». */
export const rate = (x: number | null | undefined) => (isNum(x) ? `${signed(x, 1).text.replace(/^\+/, "")} %` : "—");
/** Change in percent of a base: «−7,5 %». */
export const changePct = (cur: number, base: number) => (base ? `${signed((cur / base - 1) * 100, 1).text} %` : "—");
export const ratePp = (a: number | null, b: number | null) => (isNum(a) && isNum(b) ? `${signed(a - b, 1).text} pp` : "—");

/** Monthly or quarterly label to show: «Q3» stands for the whole quarter (the export has no months there). */
export const periodName = (p: { label: string; kind: string }) => (p.kind === "quarter" ? `${p.label} (quarter)` : p.label);
/** A rate with its sign: «+2,6 %» / «−5,5 %» (organic growth can be negative). */
export const srate = (x: number | null | undefined) => (isNum(x) ? `${signed(x, 1).text} %` : "—");

// ---- ATP variations, Full Year FY27 (the team's dashboard file) --------------------------------------------------------
export interface VarBlock {
  hires: number;
  voluntary: number;
  involuntary: number;
  /** Net change as a % of the organisation. */
  pct_org: number | null;
}
export interface VarRow {
  group: string;
  commitment: VarBlock | null;
  current: VarBlock | null;
  /** Current − commitment (pp for % Org.). */
  gap: VarBlock | null;
}
export interface FullYearView {
  file: string;
  stamp: string | null;
  rows: VarRow[];
  total: VarRow;
  checks: { id: string; ok: boolean }[];
}
