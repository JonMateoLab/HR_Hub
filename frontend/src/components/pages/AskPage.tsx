"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, apiFetch, SNAPSHOT, SNAPSHOT_NO_ENGINE_MESSAGE } from "@/lib/api";
import { useCut } from "@/lib/cut";
import type {
  Answer,
  AnswerComponent,
  AskResponse,
  ChartComponent,
  KpiComponent,
  TableComponent,
} from "@/lib/ask-types";
import { Button } from "@/components/ui/Button";
import { Markdown } from "@/components/ui/Markdown";
import { ScrollX } from "@/components/ui/ScrollX";
import { PageHeader } from "@/components/ui/PageHeader";

interface TurnView {
  key: string;
  question: string;
  pending: boolean;
  answer: Answer | null;
  error: string | null;
}

/** Suggested questions, grouped like the demo's Ask sheet. */
const CHARGEABILITY_SUGGESTIONS: SuggestionGroup[] = [
  { title: "How are we doing", items: ["How are we doing?", "Which services are furthest below target?", "What alerts are there and what explains them?"] },
  {
    title: "Where the problem is",
    items: [
      "Where do I have problems in Digital Core?",
      "Where do I have problems in AI&Data of Digital Core?",
      "Why is the chargeability of HPS so low as an industry?",
      "Where has the chargeability of Finance increased?",
    ],
  },
  {
    title: "A specific cut",
    items: [
      "Can you give me the chargeability of Talent by Job Family Group?",
      "Where do I have problems by Management Level Group in Spain?",
      "Do I have any chargeability problem by Job Family Group in Portugal?",
      "How have the M&O hours evolved?",
    ],
  },
  { title: "Keep asking", items: ["And by country?", "And only Spain?", "And by industry?"], note: "An answer keeps its scope: these chain onto the previous one, and the answer says what it inherited." },
];

export interface SuggestionGroup {
  title: string;
  items: string[];
  note?: string;
}

/** Which area's engine the page talks to. The Chargeability Ask is the default; other areas pass their own. */
export interface AskConfig {
  endpoint: string;
  title: string;
  subtitle: string;
  suggestions: SuggestionGroup[];
  /** Shown in «See how it was calculated». */
  sourceNote: string;
  /** Name used in the «cannot be reached» message. */
  apiName: string;
  /** Chargeability sends the screen's period and cut; areas without cuts send only the question. */
  usesCut: boolean;
}

export const CHARGEABILITY_ASK: AskConfig = {
  endpoint: "/api/cargable/ask",
  title: "Ask",
  subtitle: "Ask about Iberia's chargeability. Every figure comes from the hours of the selected cut; nothing is estimated or made up.",
  suggestions: CHARGEABILITY_SUGGESTIONS,
  sourceNote: "the hours of the Cargable cut",
  apiName: "The Cargable API (127.0.0.1:8100)",
  usesCut: true,
};

const strip = (understood: string) => understood.replace(/^(Understood|He entendido):\s*/i, "").replace(/\.$/, "");

function askError(e: unknown, apiName: string): string {
  if (e instanceof ApiError) {
    if (e.kind === "network") return `${apiName} cannot be reached. Check that it is running.`;
    return e.message;
  }
  return String(e);
}

function Kpi({ c }: { c: KpiComponent }) {
  return (
    <div className="rounded-md border border-hairline bg-surface px-4 py-3">
      <p className="text-caption text-muted">{c.label}</p>
      <p className="num text-title font-semibold text-ink">{c.value.display}</p>
      {c.notes?.map((n) => <p key={n} className="text-caption text-muted">{n}</p>)}
    </div>
  );
}

function Table({ c }: { c: TableComponent }) {
  const shown = c.rows.length;
  return (
    <figure>
      <figcaption className="mb-1 text-caption font-medium text-muted">{c.title}</figcaption>
      <ScrollX>
      <table className="min-w-full text-body">
        <thead>
          <tr>
            <th scope="col" className="border-b border-hairline px-2 py-1 text-left font-medium text-muted" />
            {c.columns.map((col) => (
              <th key={col} scope="col" className="border-b border-hairline whitespace-nowrap px-2 py-1 text-right font-medium text-muted">{col}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {c.rows.map((r, i) => (
            <tr key={`${r.label}-${i}`}>
              <th scope="row" className="border-b border-hairline px-2 py-1 text-left font-normal">{r.label}</th>
              {c.columns.map((col) => (
                <td key={col} className="num whitespace-nowrap border-b border-hairline px-2 py-1 text-right">{r.values[col]?.display ?? "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
        {c.total ? (
          <tfoot>
            <tr>
              <th scope="row" className="px-2 py-1 text-left font-semibold">Total</th>
              {c.columns.map((col) => (
                <td key={col} className="num whitespace-nowrap px-2 py-1 text-right font-semibold">{c.total?.[col]?.display ?? "—"}</td>
              ))}
            </tr>
          </tfoot>
        ) : null}
      </table>
      </ScrollX>
      {/* Honest count: what is on screen, and the engine's total only when it sent one. */}
      <p className="mt-1 text-caption text-muted">
        {c.rows_total !== undefined && c.rows_total !== shown ? `Showing ${shown} of ${c.rows_total} rows` : `${shown} ${shown === 1 ? "row" : "rows"}`}
      </p>
    </figure>
  );
}

/** The engine's chart as a table of its points: the same verified figures, readable at any width. */
function Chart({ c }: { c: ChartComponent }) {
  const labels = Array.from(new Set(c.series.flatMap((s) => s.points.map((p) => p.label))));
  const fmt = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 2 });
  return (
    <figure>
      <figcaption className="mb-1 text-caption font-medium text-muted">
        {c.title} <span className="font-normal">({c.unit})</span>
      </figcaption>
      <ScrollX>
      <table className="min-w-full text-body">
        <thead>
          <tr>
            <th scope="col" className="border-b border-hairline px-2 py-1" />
            {c.series.map((s) => (
              <th key={s.name} scope="col" className="border-b border-hairline whitespace-nowrap px-2 py-1 text-right font-medium text-muted">{s.name}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {labels.map((l) => (
            <tr key={l}>
              <th scope="row" className="border-b border-hairline px-2 py-1 text-left font-normal">{l}</th>
              {c.series.map((s) => {
                const p = s.points.find((x) => x.label === l);
                return <td key={s.name} className="num whitespace-nowrap border-b border-hairline px-2 py-1 text-right">{p ? fmt.format(p.value) : "—"}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      </ScrollX>
    </figure>
  );
}

function Component({ c }: { c: AnswerComponent }) {
  if (c.type === "kpi") return <Kpi c={c as KpiComponent} />;
  if (c.type === "table") return <Table c={c as TableComponent} />;
  if (c.type === "chart") return <Chart c={c as ChartComponent} />;
  return null;
}

/** «See how it was calculated» in plain words (ISSUE-191); the raw plan stays behind a folded «Technical detail». */
function HowCalculated({ a, sourceNote }: { a: Answer; sourceNote: string }) {
  const sources = a.components.map((c) => ("title" in c && c.title) || ("label" in c && (c as KpiComponent).label) || "").filter(Boolean);
  const n = a.tool_calls.length;
  return (
    <details className="text-body">
      <summary className="cursor-pointer text-muted hover:text-ink">See how it was calculated</summary>
      <div className="mt-2 space-y-2 border-l border-hairline pl-3">
        {a.understood ? <p><span className="font-medium">Understood:</span> {strip(a.understood)}.</p> : null}
        {a.assumptions?.length ? <p><span className="font-medium">Assumptions:</span> {a.assumptions.join(" ")}</p> : null}
        {sources.length ? <p><span className="font-medium">Shown:</span> {sources.join(" · ")}.</p> : null}
        <p>
          The figures are calculated by the engine from {sourceNote}
          {n ? ` (${n} ${n === 1 ? "engine query" : "engine queries"})` : ""}; the language model does not calculate.
        </p>
        <details>
          <summary className="cursor-pointer text-caption text-muted">Technical detail</summary>
          <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-sunken p-2 text-caption">{JSON.stringify(a.tool_calls, null, 2)}</pre>
        </details>
      </div>
    </details>
  );
}

function Chip({ children, onClick, disabled }: { children: string; onClick: () => void; disabled: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="rounded-full border border-border bg-surface px-3 py-1 text-body text-ink hover:bg-sunken disabled:cursor-not-allowed disabled:opacity-50"
    >
      {children}
    </button>
  );
}

function AnswerView({ turn, busy, onAsk, sourceNote }: { turn: TurnView; busy: boolean; onAsk: (q: string) => void; sourceNote: string }) {
  const a = turn.answer;
  if (turn.pending) return <p role="status" className="text-body text-muted">Asking the engine…</p>;
  if (turn.error) return <p role="alert" className="text-body text-negative">{turn.error}</p>;
  if (!a) return null;
  return (
    <div className="space-y-3">
      {a.understood ? <p className="text-caption text-muted">Understood: {strip(a.understood)}.</p> : null}
      {a.answer_md ? <Markdown text={a.answer_md} /> : a.error ? <p className="text-body text-negative">{a.error}</p> : null}
      {a.components.length ? (
        <div className="space-y-4">
          {a.components.map((c) => <Component key={c.id} c={c} />)}
        </div>
      ) : null}
      {a.clarify_options?.length ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Clarification">
          {a.clarify_options.map((o) => <Chip key={o.id} disabled={busy} onClick={() => onAsk(o.question ?? o.label)}>{o.label}</Chip>)}
        </div>
      ) : null}
      {a.alternatives?.length || a.next_steps?.length ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Next questions">
          {a.alternatives?.map((x) => <Chip key={x.label} disabled={busy} onClick={() => onAsk(x.question)}>{x.label}</Chip>)}
          {a.next_steps?.map((x) => <Chip key={x.id} disabled={busy} onClick={() => onAsk(x.question)}>{x.label}</Chip>)}
        </div>
      ) : null}
      <p className="text-caption text-muted">
        {a.verified ? "✓ Figures verified against the engine" : "Not verified: there are no figures to confirm in this answer"}
      </p>
      <HowCalculated a={a} sourceNote={sourceNote} />
    </div>
  );
}

export function AskPage({ config = CHARGEABILITY_ASK }: { config?: AskConfig }) {
  const cut = useCut();
  const [turns, setTurns] = useState<TurnView[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const seq = useRef(0);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [turns]);

  const ask = useCallback(
    async (question: string) => {
      const q = question.trim();
      if (!q || busy) return;
      const key = `t${seq.current++}`;
      setBusy(true);
      setInput("");
      setTurns((t) => [...t, { key, question: q, pending: true, answer: null, error: null }]);
      try {
        const r = await apiFetch<AskResponse>(config.endpoint, {
          method: "POST",
          body: config.usesCut ? { question: q, period: cut.period, ...(cut.asOf ? { as_of: cut.asOf } : {}) } : { question: q },
        });
        setTurns((t) => t.map((x) => (x.key === key ? { ...x, pending: false, answer: r } : x)));
      } catch (e) {
        setTurns((t) => t.map((x) => (x.key === key ? { ...x, pending: false, error: askError(e, config.apiName) } : x)));
      } finally {
        setBusy(false);
      }
    },
    [busy, cut.period, cut.asOf, config],
  );

  const newChat = () => setTurns([]);

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void ask(input);
  };

  // A frozen copy answers from recorded files; a question has no recorded answer, so say it instead of offering a box that fails.
  if (SNAPSHOT)
    return (
      <div>
        <PageHeader title={config.title} subtitle={config.subtitle} />
        <p className="rounded-md border border-accent/30 bg-accent-soft px-3 py-2.5 text-body text-ink">{SNAPSHOT_NO_ENGINE_MESSAGE}</p>
      </div>
    );

  return (
    <div>
      <PageHeader
        title={config.title}
        subtitle={config.subtitle}
        actions={<Button variant="secondary" onClick={newChat}>Clear</Button>}
      />
      <div>

        <section aria-label="Conversation" className="min-w-0">
          {turns.length === 0 ? (
            <div className="space-y-3">
              <p className="text-body text-muted">Try one of these:</p>
              {config.suggestions.map((g) => (
                <div key={g.title} className="space-y-2">
                  <p className="eyebrow">{g.title}</p>
                  <div className="flex flex-wrap gap-2">
                    {g.items.map((q) => <Chip key={q} disabled={busy} onClick={() => void ask(q)}>{q}</Chip>)}
                  </div>
                  {g.note ? <p className="text-caption text-muted">{g.note}</p> : null}
                </div>
              ))}
            </div>
          ) : (
            <ol className="space-y-6">
              {turns.map((t) => (
                <li key={t.key} className="space-y-2">
                  <p className="rounded-md bg-sunken px-3 py-2 text-body font-medium text-ink">{t.question}</p>
                  <AnswerView turn={t} busy={busy} onAsk={(q) => void ask(q)} sourceNote={config.sourceNote} />
                </li>
              ))}
            </ol>
          )}
          <div ref={endRef} />
          <form onSubmit={onSubmit} className="sticky bottom-0 mt-6 flex gap-2 bg-canvas py-3">
            <label className="sr-only" htmlFor="ask-input">Your question</label>
            <input
              id="ask-input"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={4000}
              placeholder="Type your question…"
              autoComplete="off"
              className="h-11 min-w-0 flex-1 rounded-md border border-border bg-surface px-3 text-body text-ink"
            />
            <Button type="submit" disabled={busy || !input.trim()}>Ask</Button>
          </form>
        </section>
      </div>
    </div>
  );
}
