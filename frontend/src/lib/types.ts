/** Shapes served by the chargeability API (backend/app/cargable/views.py, alerts.py, quality.py). */

/** The two blocks of columns the extract brings. */
export type SourcePeriod = "PTD" | "QTD";
/** What a sheet can be read in: the two of the extract plus the year to date, chained from the cuts (ADR-0052). */
export type Period = SourcePeriod | "YTD";

/** Where a period that is not in the extract comes from; only the year to date carries one. */
export interface PeriodBasis {
  period: string;
  fiscal_year: number;
  /** The cuts whose hours were chained, oldest first. */
  chained_from: string[];
  /** False when a closed quarter has no closing cut stored: the figure is short by those hours. */
  complete: boolean;
  note: string;
}
export type GoalSource = "official" | "dynamic" | "none";
export type Severity = "ALERTA" | "REVISAR" | "INFO";

export const CATEGORY_KEYS = ["BD", "MD&I", "M&O", "S&U", "PD&R"] as const;
export type CategoryKey = (typeof CATEGORY_KEYS)[number];
export type Categories = Record<CategoryKey, number | null>;

/** One row of any view: a service, a level, an organisation node, a country... */
export interface Row {
  label: string;
  fte: number;
  fte_share: number | null;
  std_hrs: number | null;
  chg_hrs: number | null;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  /** Variance vs goal in pp, the OFFICIAL REPORT's convention (ADR A7). */
  var_pp: number | null;
  /** Unrounded variance, what alerts use. */
  var_pp_exact: number | null;
  /** Hours short of the target (negative) or in excess (positive). Additive. */
  deficit_h: number | null;
  /**
   * What the row costs the chargeability of the WHOLE cut, in pp. The denominator is fixed, so a filter narrows the
   * numerator only and the rows add up to their total (ADR-0057). Not the same as `var_pp`, which is the row's gap
   * against its own target, measured on its own hours and not addable.
   */
  impact_pp: number | null;
  mon_var_kusd: number | null;
  prev_chg: number | null;
  prev_is_estimate: boolean;
  var_prev_pp: number | null;
  var_prev_pp_exact: number | null;
  categories: Categories;
  // tree rows
  path?: string;
  has_children?: boolean;
  direct?: boolean;
}

export interface Meta {
  load_id: string;
  period: Period;
  as_of: string | null;
}

export interface Summary extends Meta {
  total: Row;
  categories: Record<CategoryKey, { hours: number; pct: number }>;
  dq: { fail: number; warn: number; ok: number };
}

export interface RowsView extends Meta {
  rows: Row[];
  total?: Row;
}

export interface TreeView extends Meta {
  path: string;
  node: Row;
  children: Row[];
}

export type DimensionKey = "country" | "mgmt_level" | "job_family" | "industry";

export interface DimensionView extends Meta {
  dimension: DimensionKey;
  dimension_label: string;
  path: string;
  node: Row;
  rows: Row[];
}

export interface BridgeView extends Meta {
  total_kusd: number;
  rows: { label: string; mon_var_kusd: number | null; fte: number | null; share_of_total: number | null }[];
}

export interface EvolutionPoint {
  as_of: string;
  fte: number | null;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  var_pp: number | null;
  mon_var_kusd: number | null;
  prev_cut_chg: number | null;
  var_vs_prev_cut_pp: number | null;
}

export interface EvolutionView {
  period: Period;
  /** With filters: the Org Unit level the lines are (L3 services with none) and the label of the selection. */
  kind?: "l3" | "l4" | "l5" | "l6" | "l7";
  label?: string;
  cuts: string[];
  points: (EvolutionPoint & { load_id: string; categories: Categories; var_pp_exact: number | null })[];
  services: Record<string, EvolutionPoint[]>;
}

export interface Cuts {
  current: string | null;
  cuts: { load_id: string; as_of: string; source_file: string | null }[];
}

export interface AlertHit {
  rule: string;
  rule_name: string;
  severity: Severity;
  value: number;
  unit: string;
  reason: string;
  action: string;
}

export interface Contributor {
  label: string;
  mon_var_kusd: number;
  fte: number;
  chg: number | null;
  share_of_node: number | null;
}

export interface BusinessAlert {
  id: string;
  severity: Severity;
  kind: "service" | "unit" | "level";
  depth: number;
  path: string;
  label: string;
  period: Period;
  goal_source: GoalSource;
  goal_is_estimate: boolean;
  chg: number | null;
  goal: number | null;
  var_pp: number | null;
  var_pp_exact: number | null;
  mon_var_kusd: number | null;
  fte: number;
  cause: {
    top_children: Contributor[];
    category: { category: string; pct: number; ref_pct: number | null; diff_pp: number } | null;
  };
  cause_prev: {
    prev_as_of: string;
    prev_chg: number;
    top_children: { label: string; var_prev_pp: number; hours_delta: number; chg: number; prev_chg: number }[];
    category: { category: string; pct: number; prev_pct: number | null; diff_pp: number } | null;
  } | null;
  action: string;
  hits: AlertHit[];
  provisional: boolean;
}

export interface BusinessAlerts {
  load_id: string;
  period: Period;
  as_of: string | null;
  status: string;
  alerts: BusinessAlert[];
  summary: {
    total: number;
    by_severity: { ALERTA: number; REVISAR: number };
    by_rule: Record<string, number>;
    evaluated: number;
    skipped: Record<string, number>;
    previous_as_of: string | null;
    rules_not_evaluated: Record<string, string>;
  };
}

export interface QualityAlert {
  id: string;
  rule: string;
  rule_name: string;
  kind: "quality";
  severity: Severity;
  period: Period;
  key: string | null;
  value: number;
  unit: string;
  message: string;
  evidence: Record<string, unknown>;
  provisional: boolean;
}

export interface QualityAlerts {
  load_id: string;
  as_of: string | null;
  previous_as_of: string | null;
  status: string;
  alerts: QualityAlert[];
  summary: {
    total: number;
    by_severity: { ALERTA: number; REVISAR: number; INFO: number };
    by_rule: Record<string, number>;
    rules_not_evaluated: Record<string, string>;
  };
}

export interface IngestCheck {
  id: string;
  status: "ok" | "warn" | "fail";
  detail: string;
}

export interface QualityReport {
  load_id: string;
  manifest: {
    load_id: string;
    source_file: string | null;
    sha256: string;
    as_of: string[];
    rows_source: number;
    rows_fact: number;
    leaf_nodes: number;
    engine_version: string;
  };
  dq: { summary: { fail: number; warn: number; ok: number }; checks: IngestCheck[] };
}

/** GET /api/cargable/report: the home page for one selection of Iberia (all, a country, an Org Unit L3, or both). */
export interface ReportTable {
  title: string;
  rows: Row[];
  total: Row;
  /**
   * How the rows add up to their total, in impact points. `residual_pp` is what the rows do not explain, and it can
   * only come from the targets: a service measures against its OFFICIAL target and Iberia against its own, and the two
   * are not the same number. Zero wherever every row measures against the same target as the total.
   */
  adds_up?: { rows_sum_pp: number; total_pp: number; residual_pp: number; mixed_goals: boolean };
}

export interface ReportPoint {
  as_of: string;
  load_id: string;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  var_pp: number | null;
  var_vs_prev_cut_pp: number | null;
  fte: number | null;
  mon_var_kusd: number | null;
  /** Non-chargeable mix of the cut (share of the available hours), null for a cut without the selection. */
  categories: Partial<Record<"BD" | "MD&I" | "M&O" | "S&U" | "PD&R", number | null>> | null;
}

export interface ReportStatement {
  kind: "position" | "below" | "above";
  title: string;
  /** The lead sentence; empty when the statement is only its points. */
  text: string;
  /** One point per idea (the money, the previous cut, each highlighted row): the server already splits them. */
  points: string[];
}

export interface ReportView {
  load_id: string;
  period: Period;
  as_of: string | null;
  filters: {
    country: string | null;
    l3: string | null;
    l4: string | null;
    l5: string | null;
    l6: string | null;
    /** Management Level Group. */
    level: string | null;
    /** Management Level: the career level of the data itself, inside its group. */
    mgmt_level: string | null;
    options: { countries: string[]; l3: string[]; l4: string[]; l5: string[]; l6: string[]; levels: string[]; mgmt_levels: string[] };
  };
  label: string;
  /** The two periods of the extract (both are shown as tiles) plus the chained one when it is what is being read. */
  headline: Record<SourcePeriod, Row> & Partial<Record<Period, Row>>;
  /** The period being read, so no screen has to pick it out of `headline`. */
  head: Row;
  /** Available hours of the WHOLE cut: the fixed denominator every `impact_pp` divides by, so the screen can say what one point is worth. */
  impact_base_hrs: number | null;
  /** The level the table lists: L3 (services) with no filter, or the one below the deepest filter (L4 under an L3, ... L7 under an L6). */
  main: ReportTable & {
    kind: "l3" | "l4" | "l5" | "l6" | "l7";
    /** The selection has nothing below it: the table lists it among its siblings and says which one is the selected row. */
    leaf?: boolean;
    selected?: string;
    /** The level that is empty (what the table would have listed). */
    below?: string;
  };
  levels: ReportTable;
  countries: ReportTable;
  trend: { period: Period; points: ReportPoint[] };
  summary: ReportStatement[];
  category_labels: string[];
  period_basis?: PeriodBasis | null;
}

/** GET /api/cargable/focus: one selection as a meeting reads it. `deficit_h` and `impact_pp` come from `Row`. */
export type FocusRow = Row;
export interface FocusRank {
  label: string;
  value: number;
  fte: number;
}
export interface FocusView {
  load_id: string;
  period: Period;
  as_of: string | null;
  filters: ReportView["filters"];
  label: string;
  headline: Row;
  hours: { categories: Categories | null; unassigned_fte: number | null; absence_share: number | null; absence_hrs: number; std_hrs: number };
  rankings: { deficit_h: FocusRank[]; gap_pp: FocusRank[]; mon_var_kusd: FocusRank[] };
  gross_net: { below_h: number; above_h: number; net_h: number; n_below: number; n_above: number; hidden_share: number | null };
  table: { kind: string; title: string; rows: FocusRow[]; total: FocusRow; leaf?: boolean; selected?: string; below?: string };
  levels: { rows: FocusRow[]; total: FocusRow };
  tabs: { key: string; label: string }[];
  period_basis?: PeriodBasis | null;
}

/** GET /api/cargable/hours: where the hours of one non-chargeable category are. */
export type HoursCat = "BD" | "MD&I" | "M&O" | "S&U" | "PD&R" | "Absence";
export interface HoursRow {
  label: string;
  fte: number;
  /** Hours of the category in this row. */
  hours: number;
  /** Share of the selection's hours of the category (where the volume is). */
  share: number | null;
  /** Weight on the row's own available hours (how much of what it has goes to the category). */
  weight: number | null;
}
export interface HoursView {
  load_id: string;
  period: Period;
  as_of: string | null;
  filters: ReportView["filters"];
  label: string;
  category: { key: HoursCat; name: string };
  hours: number;
  share: number | null;
  std_hrs: number;
  fte: number | null;
  trend: { as_of: string; hours: number | null; share: number | null }[];
  tables: { key: string; title: string; kind: string; rows: HoursRow[] }[];
  categories: { key: HoursCat; name: string }[];
  period_basis?: PeriodBasis | null;
}

/** GET /api/cargable/analysis: what a single photo does not say, over every published cut. */
export interface AnalysisNode {
  path: string[];
  label: string;
  depth: number;
  cuts_present: number;
  cuts_below: number;
  /** Gap against the target in every cut (pp, exact); null where the node does not exist. */
  gaps: (number | null)[];
  worst: number | null;
  trend_pp: number | null;
  trend: "improves" | "worsens" | "stable" | null;
  /** Standard deviation of its chargeability jumps from one cut to the next, in pp. */
  noise_pp: number | null;
  last_jump_unusual: boolean;
  chronic: boolean;
  deficit_h: number | null;
  /** Deficit in hours, discounted by the share of cuts the node was below target. */
  sustained_h: number | null;
  fte: number;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  var_pp: number | null;
  var_pp_exact: number | null;
  made_of: { key: string; excess_pp: number; unassigned_fte: number } | null;
}
export interface AnalysisMixRow {
  label: string;
  contribution_pp: number;
  rate_pp: number;
  mix_pp: number;
  chg_from: number;
  chg_to: number;
  weight_from: number;
  weight_to: number;
  fte: number;
}
export interface AnalysisView {
  period: Period;
  label: string;
  reference: string;
  filters: ReportView["filters"];
  cuts: string[];
  kind: { first: string; second: string | null };
  thresholds: { min_fte: number; below_pp: number; trend_pp: number };
  review: { rows: AnalysisNode[]; n_below: number; n_nodes: number };
  persistence: { rows: AnalysisNode[]; counts: { chronic: number; improves: number; worsens: number; nodes: number } };
  mix: { from: string; to: string; chg_from: number; chg_to: number; total_pp: number; rate_pp: number; mix_pp: number; unassigned_pp: number; dominant: "rate" | "mix"; rows: AnalysisMixRow[] } | null;
  hidden: {
    rows: {
      label: string;
      fte: number;
      aggregate_gap_pp: number | null;
      looks_healthy: boolean;
      internal_deficit_h: number;
      units_below: number;
      units: number;
      worst: { label: string; gap_pp: number | null; deficit_h: number | null; fte: number } | null;
    }[];
  };
  period_basis?: PeriodBasis | null;
}
