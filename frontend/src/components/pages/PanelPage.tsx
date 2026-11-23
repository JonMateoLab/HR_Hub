"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api";
import { fte, hours, longDate, pct, PERIOD_SHORT } from "@/lib/format";
import type { CutMode, PanelList, RenderedCard, RenderedFocusCard } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { Async } from "@/components/ui/Async";
import { Button } from "@/components/ui/Button";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { EmptyState } from "@/components/ui/Controls";
import { Markdown } from "@/components/ui/Markdown";
import { PageHeader } from "@/components/ui/PageHeader";

/** The one thing a saved view must never be ambiguous about: which cut it is standing on. */
function CutBadge({ card }: { card: RenderedCard }) {
  if (card.cut_mode === "pinned") {
    return (
      <span
        title="Esta tarjeta está fijada a su corte: enseña siempre el resultado de esa quincena."
        className="whitespace-nowrap rounded-full border border-border bg-sunken px-2 py-0.5 text-caption font-medium text-ink"
      >
        Quincena del {longDate(card.saved_as_of)}
      </span>
    );
  }
  return (
    <span
      title="Esta tarjeta se recalcula sobre el corte más reciente cada vez que la abres."
      className="whitespace-nowrap rounded-full border border-accent/40 bg-accent/10 px-2 py-0.5 text-caption font-medium text-accent"
    >
      Último corte{card.as_of_used ? `: ${longDate(card.as_of_used)}` : ""}
    </span>
  );
}

function FocusBody({ card }: { card: RenderedFocusCard }) {
  const v = card.payload;
  if (!v) return null;
  const n = v.node;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Figure label="Chargeability" value={pct(n.chg).text} sub={<GoalBadge source={n.goal_source} />} />
        <Figure label="Objetivo" value={pct(n.goal).text} sub={<Delta value={n.var_pp} />} />
        <Figure label="Déficit" value={hours(n.deficit_hrs).text} sub="horas que faltan" />
        <Figure label="FTE" value={fte(n.fte).text} sub={`${pct(v.coverage.share).text} de Iberia`} />
      </div>
      {v.rows.length ? (
        <ol className="mt-3 space-y-1 text-caption text-muted">
          {[...v.rows]
            .filter((r) => r.deficit_hrs !== null && !r.direct)
            .sort((a, b) => (a.deficit_hrs ?? 0) - (b.deficit_hrs ?? 0))
            .slice(0, 3)
            .map((r) => (
              <li key={r.label} className="flex items-baseline justify-between gap-3">
                <span className="truncate text-ink">{r.label}</span>
                <span className="num whitespace-nowrap">
                  {pct(r.chg).text} · {hours(r.deficit_hrs).text}
                </span>
              </li>
            ))}
        </ol>
      ) : null}
    </>
  );
}

function Figure({ label, value, sub }: { label: string; value: string; sub?: ReactNode }) {
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className="num mt-0.5 text-body font-semibold text-ink">{value}</p>
      {sub ? <div className="text-caption text-muted">{sub}</div> : null}
    </div>
  );
}

function Card({
  card,
  onChange,
  onDelete,
  busy,
}: {
  card: RenderedCard;
  onChange: (id: string, mode: CutMode) => void;
  onDelete: (id: string) => void;
  busy: boolean;
}) {
  const href =
    card.kind === "focus"
      ? `/foco?${new URLSearchParams(
          Object.entries({ ...card.definition, period: card.period, ...(card.cut_mode === "pinned" ? { as_of: card.saved_as_of } : {}) })
            .filter((e): e is [string, string] => Boolean(e[1]))
            .map(([k, v]) => [k, v]),
        ).toString()}`
      : `/ask?period=${card.period}`;

  return (
    <article className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
      <header className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-body font-semibold text-ink">{card.title}</h2>
          <p className="mt-0.5 text-caption text-muted">
            {card.kind === "focus" ? "Vista de Foco" : "Consulta"} · {PERIOD_SHORT[card.period]}
          </p>
        </div>
        <CutBadge card={card} />
      </header>

      {/* a live card now standing on a later cut than when it was saved: say it, do not just show the number */}
      {card.moved ? (
        <p className="mb-3 rounded-xl border border-hairline bg-sunken px-3 py-2 text-caption text-muted">
          Recalculada sobre el corte del <strong className="text-ink">{longDate(card.as_of_used)}</strong>. La guardaste
          sobre el del {longDate(card.saved_as_of)}, así que estas cifras <strong className="text-ink">no</strong> son
          las de entonces.
        </p>
      ) : null}

      {card.stale ? (
        <p className="rounded-xl border border-dashed border-border px-3 py-3 text-caption text-muted">
          Sin cifras: {card.reason}
        </p>
      ) : card.kind === "focus" ? (
        <FocusBody card={card} />
      ) : card.payload?.answer_md ? (
        <div className="text-body">
          <Markdown text={card.payload.answer_md} />
        </div>
      ) : null}

      <footer className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-caption">
        <Link href={href} className="font-medium text-accent underline decoration-hairline underline-offset-4">
          Abrir
        </Link>
        <button
          type="button"
          disabled={busy}
          onClick={() => onChange(card.id, card.cut_mode === "pinned" ? "latest" : "pinned")}
          className="text-muted underline decoration-hairline underline-offset-4 hover:text-ink disabled:opacity-50"
        >
          {card.cut_mode === "pinned" ? "Seguir el último corte" : `Fijar al ${longDate(card.saved_as_of)}`}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => onDelete(card.id)}
          className="ml-auto text-muted underline decoration-hairline underline-offset-4 hover:text-negative disabled:opacity-50"
        >
          Quitar
        </button>
      </footer>
    </article>
  );
}

export function PanelPage() {
  const state = useApi<PanelList>("/api/cargable/panel", { render: "true" });
  const [busy, setBusy] = useState(false);

  const mutate = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      state.reload();
    } finally {
      setBusy(false);
    }
  };

  const change = (id: string, mode: CutMode) =>
    mutate(() => apiFetch(`/api/cargable/panel/${id}`, { method: "PATCH", body: { cut_mode: mode } }));
  const remove = (id: string) => mutate(() => apiFetch(`/api/cargable/panel/${id}`, { method: "DELETE" }));

  return (
    <>
      <PageHeader
        title="Mi panel"
        subtitle="Las vistas que has guardado. Ninguna guarda cifras: se recalculan con el motor cada vez que abres esta página, y cada tarjeta dice sobre qué corte está hecha."
        actions={<Button variant="secondary" onClick={() => state.reload()}>Recalcular</Button>}
      />
      <Async state={state}>
        {(data) =>
          data.cards.length === 0 ? (
            <EmptyState
              title="Todavía no has guardado ninguna vista."
              hint="En Foco, cuando tengas el perímetro que te interesa, pulsa «Guardar en Mi panel». Podrás elegir entre congelar el resultado de esa quincena o seguir el último corte."
            />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              {data.cards.map((c) => (
                <Card key={c.id} card={c} onChange={(id, m) => void change(id, m)} onDelete={(id) => void remove(id)} busy={busy} />
              ))}
            </div>
          )
        }
      </Async>
    </>
  );
}
