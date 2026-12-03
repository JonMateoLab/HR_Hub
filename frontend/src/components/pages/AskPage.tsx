"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { useCut } from "@/lib/cut";
import type {
  Answer,
  AnswerComponent,
  AskResponse,
  AskScope,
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

/**
 * Ejemplos agrupados por lo que hacen, no una lista suelta: la primera pregunta de alguien que entra aquí suele ser
 * «¿y qué le puedo preguntar?». Todas están comprobadas contra el banco de preguntas de los tests, así que ninguna
 * lleva a un «no lo he entendido».
 */
const SUGGESTIONS: { title: string; hint?: string; questions: string[] }[] = [
  {
    title: "Cómo vamos",
    questions: [
      "¿Cómo vamos?",
      "¿Qué servicios van peor frente al objetivo?",
      "¿Qué alertas hay y qué las explica?",
    ],
  },
  {
    title: "Dónde está el problema",
    questions: [
      "¿Dónde tengo los problemas en Digital Core?",
      "¿Dónde tengo los problemas de AI&Data de Digital Core?",
      "¿Por qué está tan bajo el cargable de HPS como industria?",
      "¿Dónde se ha incrementado el cargable de Finance?",
    ],
  },
  {
    title: "Un corte concreto",
    questions: [
      "¿Me puedes pasar el cargable de Talent por Job Family Group?",
      "¿Dónde tengo los problemas por Management Level Group en Spain?",
      "¿Tengo algún problema de cargable por Job Family Group en Portugal?",
      "¿Cómo han evolucionado las horas de M&O?",
    ],
  },
  {
    title: "Seguir preguntando",
    hint: "Una respuesta conserva el perímetro: estas se encadenan a la anterior y la respuesta dice qué ha heredado.",
    questions: ["¿Y por país?", "¿Y solo España?", "¿Y por industria?"],
  },
];

const strip = (understood: string) => understood.replace(/^He entendido:\s*/i, "").replace(/\.$/, "");

function askError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.kind === "network") return "No se alcanza la API de Cargable (127.0.0.1:8100). Comprueba que está arrancada.";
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
        {c.rows_total !== undefined && c.rows_total !== shown ? `Mostrando ${shown} de ${c.rows_total} filas` : `${shown} ${shown === 1 ? "fila" : "filas"}`}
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

/** «Ver cómo se calculó» in plain words (ISSUE-191); the raw plan stays behind a folded «Detalle técnico». */
function HowCalculated({ a }: { a: Answer }) {
  const sources = a.components.map((c) => ("title" in c && c.title) || ("label" in c && (c as KpiComponent).label) || "").filter(Boolean);
  const n = a.tool_calls.length;
  return (
    <details className="text-body">
      <summary className="cursor-pointer text-muted hover:text-ink">Ver cómo se calculó</summary>
      <div className="mt-2 space-y-2 border-l border-hairline pl-3">
        {a.understood ? <p><span className="font-medium">Entendido:</span> {strip(a.understood)}.</p> : null}
        {a.assumptions?.length ? <p><span className="font-medium">Supuestos:</span> {a.assumptions.join(" ")}</p> : null}
        {sources.length ? <p><span className="font-medium">Muestra:</span> {sources.join(" · ")}.</p> : null}
        <p>
          Las cifras las calcula el motor a partir de las horas del corte de Cargable
          {n ? ` (${n} ${n === 1 ? "consulta" : "consultas"} al motor)` : ""}; el modelo de lenguaje no calcula.
        </p>
        <details>
          <summary className="cursor-pointer text-caption text-muted">Detalle técnico</summary>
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
      className="rounded-md border border-border bg-surface px-3 py-1 text-body text-ink hover:bg-sunken disabled:cursor-not-allowed disabled:opacity-50"
    >
      {children}
    </button>
  );
}

function AnswerView({ turn, busy, onAsk }: { turn: TurnView; busy: boolean; onAsk: (q: string) => void }) {
  const a = turn.answer;
  if (turn.pending) return <p role="status" className="text-body text-muted">Consultando al motor…</p>;
  if (turn.error) return <p role="alert" className="text-body text-negative">{turn.error}</p>;
  if (!a) return null;
  return (
    <div className="space-y-3">
      {a.understood ? <p className="text-caption text-muted">He entendido: {strip(a.understood)}.</p> : null}
      {/* what the answer inherited instead of being told: never silent, or it is the same sin as answering something else */}
      {a.assumptions?.length ? (
        <ul className="space-y-1 rounded-xl border border-hairline bg-sunken px-3 py-2 text-caption text-muted">
          {a.assumptions.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      ) : null}
      {a.answer_md ? <Markdown text={a.answer_md} /> : a.error ? <p className="text-body text-negative">{a.error}</p> : null}
      {a.components.length ? (
        <div className="space-y-4">
          {a.components.map((c) => <Component key={c.id} c={c} />)}
        </div>
      ) : null}
      {a.clarify_options?.length ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Aclaración">
          {a.clarify_options.map((o) => <Chip key={o.id} disabled={busy} onClick={() => onAsk(o.question ?? o.label)}>{o.label}</Chip>)}
        </div>
      ) : null}
      {a.alternatives?.length || a.next_steps?.length ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Siguientes preguntas">
          {a.alternatives?.map((x) => <Chip key={x.label} disabled={busy} onClick={() => onAsk(x.question)}>{x.label}</Chip>)}
          {a.next_steps?.map((x) => <Chip key={x.id} disabled={busy} onClick={() => onAsk(x.question)}>{x.label}</Chip>)}
        </div>
      ) : null}
      <p className="text-caption text-muted">
        {a.verified ? "✓ Cifras verificadas contra el motor" : "Sin verificar: no hay cifras que confirmar en esta respuesta"}
      </p>
      <HowCalculated a={a} />
    </div>
  );
}

/** The filters Foco can hand over in the URL, so a question asked from there keeps the perimeter on screen. */
const SCREEN_KEYS = ["path", "country", "industry", "level", "mgmt_level", "job_family"] as const;

function screenScope(search: URLSearchParams): AskScope | null {
  const scope: AskScope = {};
  let any = false;
  for (const k of SCREEN_KEYS) {
    const v = search.get(k);
    if (v) {
      scope[k] = v;
      any = true;
    }
  }
  return any ? scope : null;
}

const SCOPE_LABEL: Record<string, string> = {
  path: "Unidad",
  country: "País",
  industry: "Industria",
  level: "Management Level Group",
  mgmt_level: "Management Level",
  job_family: "Job Family Group",
};

function describeScope(scope: AskScope): string {
  return SCREEN_KEYS.filter((k) => scope[k]).map((k) => `${SCOPE_LABEL[k]}: ${scope[k]}`).join(" · ");
}

export function AskPage() {
  const cut = useCut();
  const search = useSearchParams();
  const [turns, setTurns] = useState<TurnView[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const seq = useRef(0);
  /** The scope the LAST answer used. It is what makes a follow-up possible while the server stays stateless. */
  const thread = useRef<AskScope | null>(null);
  const screen = screenScope(search);
  const [keepScreen, setKeepScreen] = useState(true);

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
        const r = await apiFetch<AskResponse>("/api/cargable/ask", {
          method: "POST",
          body: {
            question: q,
            period: cut.period,
            ...(cut.asOf ? { as_of: cut.asOf } : {}),
            // the screen's perimeter, and the scope the previous answer used: the thread wins over the screen
            ...(keepScreen && screen ? { context: screen } : {}),
            ...(thread.current ? { previous: thread.current } : {}),
          },
        });
        // keep the scope ONLY when the engine reported one: after "I have no context" the thread stays empty
        thread.current = r.context_used ?? thread.current;
        setTurns((t) => t.map((x) => (x.key === key ? { ...x, pending: false, answer: r } : x)));
      } catch (e) {
        setTurns((t) => t.map((x) => (x.key === key ? { ...x, pending: false, error: askError(e) } : x)));
      } finally {
        setBusy(false);
      }
    },
    [busy, cut.period, cut.asOf, keepScreen, screen],
  );

  const newChat = () => {
    thread.current = null;
    setTurns([]);
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void ask(input);
  };

  return (
    <div>
      <PageHeader
        title="Consulta"
        subtitle="Pregunta sobre la chargeability de Iberia. Cada cifra sale de las horas del corte seleccionado; nada se estima ni se inventa."
        actions={<Button variant="secondary" onClick={newChat}>Limpiar</Button>}
      />
      <div>
        {screen ? (
          <section
            aria-label="Perímetro de la pantalla"
            className="mb-5 rounded-2xl border border-hairline bg-surface p-4 shadow-card"
          >
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <span className="eyebrow">Preguntando sobre</span>
              {/* el perímetro heredado de Foco es un filtro puesto; «Total Iberia» no filtra nada, es una etiqueta */}
              <span className={keepScreen ? "pill pill-filter" : "pill pill-tag"}>
                {keepScreen ? describeScope(screen) : "Total Iberia"}
              </span>
              <button
                type="button"
                onClick={() => setKeepScreen((v) => !v)}
                className="ml-auto text-caption text-muted underline decoration-hairline underline-offset-4 hover:text-ink"
              >
                {keepScreen ? "Preguntar sobre toda Iberia" : "Volver al perímetro de Foco"}
              </button>
            </div>
            <p className="mt-2 text-caption text-muted">
              {keepScreen
                ? "Vienes de Foco: las preguntas que no nombren otro ámbito usan estos filtros, y la respuesta lo dice."
                : "Las preguntas se responden sobre toda Iberia."}
            </p>
          </section>
        ) : null}

        <section aria-label="Conversación" className="min-w-0">
          {turns.length === 0 ? (
            <div className="space-y-3">
              <p className="text-body text-muted">
                Pregunta con tus palabras. No hay modelo de lenguaje detrás: el motor calcula cada cifra y la respuesta
                dice qué ha entendido. Por ejemplo:
              </p>
              {SUGGESTIONS.map((group) => (
                <div key={group.title}>
                  <p className="eyebrow mb-2">{group.title}</p>
                  <div className="flex flex-wrap gap-2">
                    {group.questions.map((s) => (
                      <Chip key={s} disabled={busy} onClick={() => void ask(s)}>
                        {s}
                      </Chip>
                    ))}
                  </div>
                  {group.hint ? <p className="mt-1.5 max-w-[80ch] text-caption text-muted">{group.hint}</p> : null}
                </div>
              ))}
            </div>
          ) : (
            <ol className="space-y-6">
              {turns.map((t) => (
                <li key={t.key} className="space-y-2">
                  <p className="rounded-md bg-sunken px-3 py-2 text-body font-medium text-ink">{t.question}</p>
                  <AnswerView turn={t} busy={busy} onAsk={(q) => void ask(q)} />
                </li>
              ))}
            </ol>
          )}
          <div ref={endRef} />
          <form onSubmit={onSubmit} className="sticky bottom-0 mt-6 flex gap-2 bg-canvas py-3">
            <label className="sr-only" htmlFor="ask-input">Tu pregunta</label>
            <input
              id="ask-input"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={4000}
              placeholder="Escribe tu pregunta…"
              autoComplete="off"
              className="h-11 min-w-0 flex-1 rounded-md border border-border bg-surface px-3 text-body text-ink"
            />
            <Button type="submit" disabled={busy || !input.trim()}>Preguntar</Button>
          </form>
        </section>
      </div>
    </div>
  );
}
