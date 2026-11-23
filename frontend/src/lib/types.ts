/** Shapes served by the chargeability API (backend/app/cargable/views.py, alerts.py, quality.py). */

import type { Answer } from "./ask-types";

export type Period = "PTD" | "QTD";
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

/* --- Foco: un perímetro que acumula filtros, con su desglose y la evidencia de cada cifra --- */

export type BreakdownKey = "org" | "level" | DimensionKey;

/** De dónde sale una cifra: corte, filtros, numerador, denominador, fórmula y filas sumadas. */
export interface Evidence {
  formula: string;
  numerator: { name: string; value: number | null };
  denominator: { name: string; value: number | null };
  result: number | null;
  goal: { value: number | null; source: GoalSource; label: string };
  deficit: { formula: string; value: number | null };
  filters: FocusChip[];
  rows: {
    leaves: number;
    excel_rows: [number, number] | null;
    source_file: string | null;
    sha256: string | null;
  };
  as_of: string | null;
  period: Period;
}

export interface FocusChip {
  key: string;
  label: string;
  value: string;
  /** For a path chip: the path left after removing this crumb and everything under it. */
  remove_to?: string | null;
}

export interface FocusRow extends Row {
  /** Net hours vs the goal: `chg_hrs − goal × std_hrs`. Negative = hours missing. */
  deficit_hrs: number | null;
  evidence: Evidence;
  filter_key?: string;
  filter_value?: string;
}

export interface FocusView extends Meta {
  path: string;
  by: BreakdownKey;
  by_label: string;
  breakdowns: { key: BreakdownKey; label: string }[];
  filters: FocusChip[];
  is_total: boolean;
  coverage: { fte: number; fte_total: number; share: number | null; scope_label: string };
  node: FocusRow;
  rows: FocusRow[];
  rankings: {
    order: string[];
    labels: Record<string, string>;
    top: Record<string, string[]>;
    /** False when the three measures disagree on who is worst: the page must say so. */
    agree: boolean;
  };
}

/* --- Mi panel: una vista guardada es una DEFINICIÓN, nunca una cifra --- */

/**
 * Cómo quiere mirar el tiempo una tarjeta. Es la distinción que evita el engaño del Excel guardado:
 * `pinned` es el resultado de esa quincena, congelado; `latest` es una pregunta viva, recalculada en cada corte.
 */
export type CutMode = "pinned" | "latest";

export interface PanelCard {
  id: string;
  kind: "focus" | "consulta";
  title: string;
  position: number;
  created_at: string;
  period: Period;
  cut_mode: CutMode;
  /** The cut the card was saved on. */
  saved_as_of: string;
  definition: Record<string, string | null>;
}

interface RenderedBase extends PanelCard {
  /** True when it could not be recomputed: then there are no figures at all, only `reason`. */
  stale: boolean;
  reason: string | null;
  as_of_used: string | null;
  /** A `latest` card now computed on a cut later than the one it was saved on: the page must say so. */
  moved: boolean;
}

export interface RenderedFocusCard extends RenderedBase {
  kind: "focus";
  payload: FocusView | null;
}

export interface RenderedConsultaCard extends RenderedBase {
  kind: "consulta";
  payload: Answer | null;
}

export type RenderedCard = RenderedFocusCard | RenderedConsultaCard;

export interface PanelList {
  owner: string;
  cards: RenderedCard[];
}

/* --- Cargar un corte: subir NO es publicar --- */

export interface DqCheck {
  id: string;
  status: "ok" | "warn" | "fail";
  detail: string;
}

export interface Headline {
  period: Period;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  var_pp: number | null;
  fte: number | null;
  std_hrs: number | null;
  chg_hrs: number | null;
  mon_var_kusd: number | null;
}

/** What moved against the previously published cut: the thing that gives away a wrong file. */
export interface VsPrevious {
  as_of: string | null;
  periods: Record<
    string,
    {
      fte_before: number | null;
      fte_after: number | null;
      fte_delta: number | null;
      chg_before: number | null;
      chg_after: number | null;
      chg_delta_pp: number | null;
    }
  >;
  units_appeared: string[];
  units_gone: string[];
}

export interface StagedCut {
  staged_id: string;
  source_file: string | null;
  sha256: string | null;
  as_of: string | null;
  rows_source: number | null;
  rows_fact: number | null;
  leaf_nodes: number | null;
  engine_version: string | null;
  dq: { summary: Record<string, number>; checks: DqCheck[] };
  blocking: DqCheck[];
  warnings: DqCheck[];
  /** False when a quality check failed: then the cut cannot be published at all. */
  can_publish: boolean;
  headline: Record<string, Headline>;
  vs_previous: VsPrevious | null;
  replaces: { load_id: string; as_of: string | null; source_file: string | null } | null;
  timings_s: Record<string, number>;
}

export interface PublishResult {
  published: string;
  as_of: string | null;
  current: string | null;
  alerts: number | null;
  timings_s: Record<string, number>;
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
}

export interface ReportStatement {
  kind: "position" | "below" | "above";
  title: string;
  text: string;
}

export interface ReportView {
  load_id: string;
  period: Period;
  as_of: string | null;
  filters: { country: string | null; l3: string | null; options: { countries: string[]; l3: string[] } };
  label: string;
  headline: Record<Period, Row>;
  /** Org Unit L3 rows, or the L4 of the chosen L3. */
  main: ReportTable & { kind: "l3" | "l4" };
  levels: ReportTable;
  countries: ReportTable;
  trend: { period: Period; points: ReportPoint[] };
  summary: ReportStatement[];
  category_labels: string[];
}
