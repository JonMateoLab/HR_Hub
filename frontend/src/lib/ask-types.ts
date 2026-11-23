/** Wire types of Consulta (POST /api/cargable/ask). Mirrors the answer built by backend/app/cargable/ask.py. */

export interface ClarifyOption {
  id: string;
  label: string;
  /** The full question to ask when the option is chosen (falls back to the label). */
  question?: string;
}
export interface NextStep {
  id: string;
  label: string;
  question: string;
}
export interface Alternative {
  label: string;
  question: string;
}
/** A figure the engine computed: `display` is the text to show, never re-formatted here. */
export interface Fact {
  value: number | null;
  unit: string;
  display: string;
}
export interface KpiComponent {
  id: string;
  type: "kpi";
  label: string;
  value: Fact;
  /** Extra lines under the figure (target, impact, change vs the previous period). */
  notes?: string[];
}
export interface TableComponent {
  id: string;
  type: "table";
  title: string;
  columns: string[];
  rows: { label: string; values: Record<string, Fact> }[];
  rows_total?: number;
  total?: Record<string, Fact>;
}
export interface ChartComponent {
  id: string;
  type: "chart";
  kind: string;
  title: string;
  unit: string;
  series: { name: string; points: { label: string; value: number }[] }[];
}
export interface OtherComponent {
  id: string;
  type: string;
  title?: string;
}
export type AnswerComponent = KpiComponent | TableComponent | ChartComponent | OtherComponent;

export interface ToolCall {
  tool: string;
  args?: Record<string, unknown>;
}

/**
 * The perimeter that travels WITH a question: the screen's filters, or the scope the previous answer used.
 * Consulta stays stateless — the server remembers nothing, the context goes back and forth.
 */
export interface AskScope {
  path?: string | null;
  country?: string | null;
  industry?: string | null;
  level?: string | null;
  mgmt_level?: string | null;
  job_family?: string | null;
  dim?: string | null;
}

/** What an answer shows, whether it came from POST /api/ask or from a reloaded conversation. */
export interface Answer {
  turn_id: string;
  answer_md: string | null;
  verified: boolean;
  outcome?: string | null;
  understood?: string | null;
  assumptions?: string[] | null;
  clarify_options?: ClarifyOption[] | null;
  next_steps?: NextStep[] | null;
  alternatives?: Alternative[] | null;
  components: AnswerComponent[];
  tool_calls: ToolCall[];
  /** The scope this answer actually used. Send it back as `previous` so the next question continues the thread. */
  context_used?: AskScope | null;
  error?: string | null;
}

export interface AskResponse extends Omit<Answer, "turn_id"> {
  conversation_id?: string | null;
  turn_id: string;
}
