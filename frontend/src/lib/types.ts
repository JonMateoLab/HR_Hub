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
  /** El mismo reparto en el periodo ANTERIOR (estimado): de qué se mueve el cargable dentro del propio corte. */
  prev_categories: Categories;
  /** Ausencia sobre las horas disponibles. Está FUERA de la base, así que no es un trozo del 100 % como las demás. */
  absence_pct: number | null;
  /** Horas de S&U traducidas a personas a tiempo completo del periodo: capacidad disponible sin asignar. */
  bench_fte: number | null;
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

/** Una fila del split de horas: sus horas de la categoría, su peso dentro de la fila y su parte del nodo. */
export interface HoursRow {
  label: string;
  hours: number;
  /** Esas horas sobre las horas disponibles de ESTA fila: quién tiene más peso de la categoría. */
  pct: number | null;
  /** Qué parte de las horas del nodo se concentra aquí. Null cuando el nodo no tiene horas de esa categoría. */
  share: number | null;
  std_hrs: number | null;
  fte: number;
  chg: number | null;
  path?: string;
  direct?: boolean;
  filter_key?: string;
  filter_value?: string;
}

/** Dónde están las horas de UNA categoría no cargable, por todas las dimensiones a la vez y corte a corte. */
export interface HoursSplit extends Meta {
  category: { key: string; label: string; outside_base: boolean };
  path: string;
  scope_label: string;
  node: HoursRow & { goal: number | null; goal_source: GoalSource; var_pp: number | null; bench_fte: number | null };
  cuts: { as_of: string; hours: number | null; pct: number | null; chg: number | null; std_hrs: number | null }[];
  by: { key: BreakdownKey; label: string; rows: HoursRow[] }[];
  /** Hasta dónde llega el dato: el extracto no trae cliente, proyecto ni persona. */
  deepest: string;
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
  /** La ficha de una unidad: cuando se mira la organización, su Management Level Group viaja al lado. */
  secondary: { by: BreakdownKey; by_label: string; rows: FocusRow[] } | null;
  /** Lo que el lateral puede ofrecer en cada filtro: los valores que siguen existiendo con los demás puestos. */
  options: { l3: string[] } & Partial<Record<DimensionKey | "level", string[]>>;
  rankings: {
    order: string[];
    labels: Record<string, string>;
    top: Record<string, string[]>;
    /** False when the three measures disagree on who is worst: the page must say so. */
    agree: boolean;
  };
  /** Con qué comparar el reparto de horas de una fila: el mismo reparto en el total de Iberia. */
  reference: { label: string; chg: number | null; categories: Categories; absence_pct: number | null; bench_fte: number | null };
  /** Déficit BRUTO frente a NETO del desglose: cuánto del problema tapan las filas que van por encima. */
  spread: {
    deficit_hrs: number;
    surplus_hrs: number;
    net_hrs: number;
    offset_share: number | null;
    rows_below: number;
    rows_above: number;
    rows_without_goal: number;
  };
}

/* --- Análisis entre cortes: lo que una sola foto no dice --- */

/** Lo que ese nodo se mueve de un corte al siguiente. `within_noise` = el último salto no es excepcional para él. */
export interface Noise {
  sigma_pp: number | null;
  last_step_pp: number | null;
  within_noise: boolean | null;
  cuts?: number;
}

export interface Trend {
  change_pp: number | null;
  label: "mejora" | "empeora" | "estable" | null;
}

export interface ChronicityPoint {
  as_of: string | null;
  var_pp: number | null;
  chg: number | null;
  goal: number | null;
  deficit_hrs: number | null;
  fte: number | null;
}

export interface ChronicityRow {
  path: string;
  label: string;
  depth: number;
  fte: number | null;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  var_pp: number | null;
  deficit_hrs: number | null;
  mon_var_kusd: number | null;
  cuts_present: number;
  cuts_below: number;
  worst_pp: number | null;
  mean_pp: number | null;
  chronic: boolean;
  new: boolean;
  trend: Trend;
  noise: Noise;
  series: ChronicityPoint[];
}

export interface MixRow {
  label: string;
  rate_pp: number;
  mix_pp: number;
  total_pp: number;
  chg: number;
  prev_chg: number;
  chg_change_pp: number;
  weight: number;
  prev_weight: number;
  weight_change_pp: number;
  fte: number | null;
  prev_fte: number | null;
}

export interface MisleadingRow {
  label: string;
  path: string;
  fte: number | null;
  chg: number | null;
  goal: number | null;
  goal_source: GoalSource;
  var_pp: number | null;
  deficit_hrs: number | null;
  /** El agregado está en objetivo: lo que pasa dentro no se ve desde fuera. */
  looks_fine: boolean;
  /** Déficit BRUTO de sus hijas por debajo: el trabajo que hay dentro, sin compensar. */
  hidden_hrs: number;
  children_below: number;
  children: number;
  worst_child: {
    label: string;
    path: string;
    var_pp: number | null;
    deficit_hrs: number | null;
    fte: number | null;
    chg: number | null;
    goal: number | null;
  };
}

export interface PriorityRow extends Omit<ChronicityRow, "series" | "noise" | "worst_pp" | "mean_pp"> {
  /** `déficit × cortes por debajo ÷ cortes`: las horas que faltan, descontadas si el problema es de un corte suelto. */
  persistent_hrs: number;
  cuts_below_share: number;
  bench_fte: number | null;
  absence_pct: number | null;
  category: { category: CategoryKey; diff_pp: number; pct: number; ref_pct: number | null } | null;
}

export interface Analysis {
  period: Period;
  cuts: (string | null)[];
  chronicity: {
    period: Period;
    cuts: (string | null)[];
    below_pp: number;
    min_fte: number;
    rows: ChronicityRow[];
    summary: { nodes: number; chronic: number; new: number; improving: number; worsening: number };
  };
  mix:
    | { period: Period; available: false; reason: string }
    | {
        period: Period;
        available: true;
        as_of: string | null;
        prev_as_of: string | null;
        chg: number | null;
        prev_chg: number | null;
        change_pp: number;
        rate_pp: number;
        mix_pp: number;
        /** Lo que no cuadra (unidades que entran o salen): se declara, nunca se reparte. */
        residual_pp: number;
        driver: "tasa" | "mix";
        rows: MixRow[];
      };
  misleading: { period: Period; as_of?: string | null; min_fte?: number; rows: MisleadingRow[] };
  priorities: {
    period: Period;
    as_of: string | null;
    criterion: string;
    criterion_label: string;
    rows: PriorityRow[];
    total_nodes: number;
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
  /** Cuánto se mueve ESTE nodo por corte. No cambia el umbral: dice si el salto es excepcional para él. */
  noise: Noise | null;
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

/** GET /api/cargable/report: la portada del área sobre el perímetro compartido (ADR-0050). */
export interface ReportTable {
  title: string;
  rows: Row[];
  total: Row;
  /** La dimensión cuyo filtro esta tabla ignora, porque es donde se elige (`null` si no hay ninguno puesto). */
  ignores?: string | null;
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
  /** El perímetro compartido: el nodo del árbol, los cinco detalles, las piezas con su aspa y lo que aún se puede elegir. */
  filters: {
    path: string;
    details: Record<string, string | null>;
    chips: { key: string; label: string; value: string; remove_to?: string | null }[];
    options: Record<string, string[]>;
  };
  label: string;
  headline: Record<Period, Row>;
  /** Las unidades que cuelgan del perímetro: los servicios en la raíz, y los hijos del nodo dentro de uno. */
  main: ReportTable & { kind: "node" };
  levels: ReportTable;
  countries: ReportTable;
  trend: { period: Period; points: ReportPoint[] };
  summary: ReportStatement[];
  category_labels: string[];
}
