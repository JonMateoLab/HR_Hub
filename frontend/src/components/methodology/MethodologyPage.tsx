"use client";

import Link from "next/link";
import { useEffect } from "react";
import { Async } from "@/components/ui/Async";
import { fte, longDate } from "@/lib/format";
import { AREAS, PRINCIPLES, UPDATE_RULE, type MethodArea } from "@/lib/methodology";
import { SnapshotNotice } from "@/components/ui/SnapshotNotice";
import { useApi } from "@/lib/use-api";

type CheckStatus = "ok" | "warn" | "fail" | "info";

interface LiveCheck {
  id: string;
  label: string;
  status: CheckStatus;
  detail: string;
}

interface LiveSource {
  label: string;
  file: string | null;
  as_of: string | null;
  rows: number | null;
  note: string;
}

/** One step of the funnel from the raw file to the published population: what it removed and what survived it. */
interface ReconStep {
  id: string;
  label: string;
  removed: number | null;
  rows: number;
}

interface ReconPeriod {
  period: string;
  published_fte: number;
  source_total_fte: number;
  diff_fte: number;
}

interface Reconciliation {
  steps: ReconStep[];
  leaves: number;
  periods: ReconPeriod[];
}

interface LiveArea {
  id: string;
  name: string;
  status: "live" | "soon";
  sources: LiveSource[];
  checks: LiveCheck[];
  summary: Record<CheckStatus, number>;
  reconciliation: Reconciliation | null;
}

interface Quality {
  generated_at: string;
  areas: LiveArea[];
}

interface SemMetric {
  id: string;
  label: string;
  kind: "sum" | "ratio" | "derived" | "label";
  unit: string;
  additive: boolean;
  formula?: string;
  definition?: string;
}

interface SemArea {
  area: string;
  metrics: SemMetric[];
  rules: { rules: { id: string; text: string }[] };
}

const UNIT_TEXT: Record<string, string> = { fte: "FTE", hours: "hours", pct: "%", pp: "pp", kusd: "$K", text: "text", positions: "positions" };
const KIND_TEXT: Record<SemMetric["kind"], string> = { sum: "sum", ratio: "ratio", derived: "derived", label: "source value" };

const STATUS_STYLE: Record<CheckStatus, { text: string; cls: string }> = {
  ok: { text: "OK", cls: "bg-positive/10 text-positive" },
  warn: { text: "WARN", cls: "bg-[#B45309]/10 text-[#B45309]" },
  fail: { text: "FAIL", cls: "bg-negative/10 text-negative" },
  info: { text: "INFO", cls: "bg-canvas text-muted ring-1 ring-inset ring-hairline" },
};

function Badge({ status }: { status: CheckStatus }) {
  const s = STATUS_STYLE[status];
  return <span className={`inline-block min-w-[3.25rem] rounded-full px-2 py-0.5 text-center text-caption font-semibold ${s.cls}`}>{s.text}</span>;
}

/** Methodology & data quality: the written definitions of every area (lib/methodology.ts) next to the checks of the files loaded now. */
export function MethodologyPage() {
  const state = useApi<Quality>("/api/methodology/quality");
  // the sections arrive after the data: honour a link like /methodology#talent-acquisition
  useEffect(() => {
    if (!state.data) return;
    const id = decodeURIComponent(window.location.hash.slice(1));
    if (id) document.getElementById(id)?.scrollIntoView();
  }, [state.data]);
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-hairline bg-surface">
        <div className="mx-auto flex max-w-[1480px] flex-wrap items-center gap-4 px-4 py-3 md:px-6">
          <Link href="/" className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-caption font-medium text-muted hover:border-accent/40 hover:text-ink" title="Back to all HR areas">
            <span aria-hidden="true">←</span> All areas
          </Link>
          <div className="leading-tight">
            <p className="text-body font-semibold tracking-tight text-ink">Methodology &amp; data quality</p>
            <p className="text-caption text-muted">HR Hub · Iberia</p>
          </div>
        </div>
      </header>
      <div className="mx-auto flex w-full max-w-[1480px] flex-1 flex-col lg:flex-row">
        <aside aria-label="Contents" className="border-b border-hairline bg-surface px-4 py-4 lg:sticky lg:top-0 lg:w-[17rem] lg:shrink-0 lg:self-start lg:border-b-0 lg:border-r lg:px-5">
          <p className="eyebrow mb-2">Contents</p>
          <nav className="flex flex-wrap gap-x-4 gap-y-1 lg:flex-col lg:gap-1">
            <a href="#principles" className="text-body text-muted hover:text-ink">
              Principles
            </a>
            {AREAS.map((a) => (
              <a key={a.id} href={`#${a.id}`} className="text-body text-muted hover:text-ink">
                {a.name}
                {a.status === "soon" ? <span className="text-caption"> · soon</span> : null}
              </a>
            ))}
            <a href="#keeping-it-up-to-date" className="text-body text-muted hover:text-ink">
              Keeping this page up to date
            </a>
          </nav>
        </aside>
        <main id="contenido" className="min-w-0 flex-1 px-4 py-6 md:px-6 lg:px-8">
          <SnapshotNotice />
          <h1 className="text-title font-semibold tracking-tight text-ink">Methodology &amp; data quality</h1>
          <p className="mt-1 max-w-[70ch] text-body text-muted">
            What each area reads, how each figure is defined and what it cannot say. The file lists and the data quality checks are calculated now, from the files the portal has loaded.
          </p>
          <section id="principles" className="mt-8 scroll-mt-4 border-t border-hairline pt-6">
            <h2 className="mb-4 text-body font-semibold tracking-tight text-accent">Principles that apply to every area</h2>
            <Terms items={PRINCIPLES} />
          </section>
          <Async state={state} compact>
            {(q) => (
              <>
                <p className="mt-6 text-caption text-muted">Checks calculated on {q.generated_at.replace("T", " ").replace("+00:00", " UTC")}.</p>
                {AREAS.map((a) => (
                  <Area key={a.id} area={a} live={q.areas.find((x) => x.id === a.id)} />
                ))}
              </>
            )}
          </Async>
          <section id="keeping-it-up-to-date" className="mt-8 scroll-mt-4 border-t border-hairline pt-6">
            <h2 className="mb-3 text-body font-semibold tracking-tight text-accent">Keeping this page up to date</h2>
            <ul className="list-disc space-y-1.5 pl-5 text-body text-ink">
              {UPDATE_RULE.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </section>
        </main>
      </div>
    </div>
  );
}

function Terms({ items }: { items: { term: string; text: string }[] }) {
  return (
    <dl className="grid gap-x-6 gap-y-3 md:grid-cols-[13rem_1fr]">
      {items.map((t) => (
        <div key={t.term} className="contents">
          <dt className="text-body font-medium text-ink">{t.term}</dt>
          <dd className="text-body text-muted">{t.text}</dd>
        </div>
      ))}
    </dl>
  );
}

function Dictionary({ sem }: { sem: SemArea }) {
  return (
    <>
      <h3 className="eyebrow mb-2 mt-5">Metric dictionary</h3>
      <p className="mb-2 max-w-[75ch] text-caption text-muted">
        Generated from the semantic layer (config/hr_semantic), the same file Ask reads and the tests compare with the engine. A ratio is always recalculated from the sums and never added.
      </p>
      <div className="overflow-x-auto rounded-xl border border-hairline">
        <table className="w-full min-w-[680px] border-collapse text-caption">
          <caption className="sr-only">Metric dictionary</caption>
          <thead>
            <tr className="bg-canvas text-left text-muted">
              <th className="px-3 py-2 font-medium">Metric</th>
              <th className="px-3 py-2 font-medium">Type</th>
              <th className="px-3 py-2 font-medium">Unit</th>
              <th className="px-3 py-2 font-medium">Formula and meaning</th>
            </tr>
          </thead>
          <tbody>
            {sem.metrics.map((m) => (
              <tr key={m.id} className="border-t border-hairline align-top">
                <td className="px-3 py-2 font-medium text-ink">{m.label}</td>
                <td className="px-3 py-2 text-muted">
                  {KIND_TEXT[m.kind]}
                  {m.additive ? " · additive" : ""}
                </td>
                <td className="px-3 py-2 text-muted">{UNIT_TEXT[m.unit] ?? m.unit}</td>
                <td className="px-3 py-2 text-muted">
                  {m.formula ? <span className="block text-ink">{m.formula}</span> : null}
                  {m.definition}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sem.rules.rules.length ? (
        <>
          <h3 className="eyebrow mb-2 mt-5">Business rules</h3>
          <ul className="list-disc space-y-1.5 pl-5 text-body text-ink">
            {sem.rules.rules.map((r) => (
              <li key={r.id}>{r.text}</li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

/**
 * From the raw file to the published figure: the count BEFORE the exclusions, what each one removes, and the published
 * population checked against the total row the sheet carries itself (which the engine never reads as a figure).
 *
 * The point is that nobody has to take the published number on trust: the chain from the file is on the page.
 */
function Funnel({ recon, area }: { recon: Reconciliation; area: string }) {
  return (
    <>
      <h3 className="eyebrow mb-2 mt-5">From the file to the published figure</h3>
      <p className="mb-2 max-w-[75ch] text-caption text-muted">
        The count before each exclusion and what that exclusion takes out. Nothing here is a filter of the portal: the hidden
        units and the filters of each screen act on the population below, never on this chain.
      </p>
      <div className="overflow-x-auto rounded-xl border border-hairline">
        <table className="w-full min-w-[520px] border-collapse text-caption">
          <caption className="sr-only">{`${area}: from the rows of the file to the published population`}</caption>
          <thead>
            <tr className="bg-canvas text-left text-muted">
              <th className="px-3 py-2 font-medium">Step</th>
              <th className="px-3 py-2 text-right font-medium">Removed</th>
              <th className="px-3 py-2 text-right font-medium">Rows left</th>
            </tr>
          </thead>
          <tbody>
            {recon.steps.map((st, i) => (
              <tr key={st.id} className={(i ? "border-t border-hairline " : "") + "align-top"}>
                <td className="px-3 py-2 text-ink">{st.label}</td>
                <td className="num px-3 py-2 text-right text-muted">
                  {st.removed == null ? "" : st.removed === 0 ? "none" : fte(-st.removed).text}
                </td>
                <td className="num px-3 py-2 text-right text-ink">{fte(st.rows).text}</td>
              </tr>
            ))}
            <tr className="border-t border-hairline bg-canvas align-top font-medium">
              <td className="px-3 py-2 text-ink">Published population</td>
              <td className="px-3 py-2" />
              <td className="num px-3 py-2 text-right text-ink">{fte(recon.leaves).text}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul className="mt-2 space-y-1 text-caption text-muted">
        {recon.periods.map((p) => (
          <li key={p.period}>
            <span className="text-ink">{p.period}</span>: {fte(p.published_fte, 1).text} FTE published against{" "}
            {fte(p.source_total_fte, 1).text} in the total row of the sheet itself
            {Math.abs(p.diff_fte) < 0.05 ? " — they match" : <span className="text-negative"> — they differ by {fte(p.diff_fte, 1).text}</span>}.
          </li>
        ))}
      </ul>
    </>
  );
}

function Area({ area, live }: { area: MethodArea; live: LiveArea | undefined }) {
  const sem = useApi<SemArea>(area.status === "live" ? `/api/semantic/hr/${area.id}` : null);
  const sum = live?.summary;
  return (
    <section id={area.id} className="mt-8 scroll-mt-4 border-t border-hairline pt-6">
      <div className="mb-1 flex flex-wrap items-center gap-3">
        <h2 className="text-body font-semibold tracking-tight text-accent">{area.name}</h2>
        <span className={"rounded-full px-2 py-0.5 text-caption font-medium " + (area.status === "live" ? "bg-positive/10 text-positive" : "bg-canvas text-muted ring-1 ring-inset ring-hairline")}>
          {area.status === "live" ? "● Live" : "Coming soon"}
        </span>
        {sum && area.status === "live" ? (
          <span className="text-caption text-muted">
            {sum.ok} OK · {sum.warn} warnings · {sum.fail} failures · {sum.info} notes
          </span>
        ) : null}
      </div>
      <p className="max-w-[75ch] text-body text-muted">{area.purpose}</p>

      <h3 className="eyebrow mb-2 mt-5">Sources</h3>
      <ul className="space-y-2 text-body">
        {area.sources.map((s) => (
          <li key={s.what}>
            <span className="text-ink">{s.what}</span> <span className="text-muted">{s.where}</span>
          </li>
        ))}
        {area.sources.length === 0 ? <li className="text-muted">None yet.</li> : null}
      </ul>
      {live && live.sources.length ? (
        <div className="mt-3 overflow-x-auto rounded-xl border border-hairline">
          <table className="w-full min-w-[560px] border-collapse text-caption">
            <caption className="sr-only">{`${area.name}: files loaded now`}</caption>
            <thead>
              <tr className="bg-canvas text-left text-muted">
                <th className="px-3 py-2 font-medium">Loaded now</th>
                <th className="px-3 py-2 font-medium">Date</th>
                <th className="px-3 py-2 text-right font-medium">Rows</th>
                <th className="px-3 py-2 font-medium">Note</th>
              </tr>
            </thead>
            <tbody>
              {live.sources.map((s) => (
                <tr key={`${s.label}-${s.file}`} className="border-t border-hairline align-top">
                  <td className="px-3 py-2 text-ink">
                    {s.file ?? s.label}
                    <span className="block text-muted">{s.label}</span>
                  </td>
                  <td className="px-3 py-2 text-ink">{s.as_of ? longDate(s.as_of) : "—"}</td>
                  <td className="num px-3 py-2 text-right text-ink">{s.rows != null ? s.rows.toLocaleString("es-ES") : "—"}</td>
                  <td className="px-3 py-2 text-muted">{s.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {live?.reconciliation ? <Funnel recon={live.reconciliation} area={area.name} /> : null}

      {area.definitions.length ? (
        <>
          <h3 className="eyebrow mb-2 mt-5">Definitions</h3>
          <Terms items={area.definitions} />
        </>
      ) : null}

      {sem.data ? <Dictionary sem={sem.data} /> : null}

      <h3 className="eyebrow mb-2 mt-5">Data quality</h3>
      {live ? (
        <div className="overflow-x-auto rounded-xl border border-hairline">
          <table className="w-full min-w-[620px] border-collapse text-caption">
            <caption className="sr-only">{`${area.name}: data quality checks`}</caption>
            <tbody>
              {live.checks.map((c, i) => (
                <tr key={c.id} className={(i ? "border-t border-hairline " : "") + "align-top"}>
                  <td className="w-20 px-3 py-2">
                    <Badge status={c.status} />
                  </td>
                  <td className="w-[16rem] px-3 py-2 font-medium text-ink">{c.label}</td>
                  <td className="px-3 py-2 text-muted">{c.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-body text-muted">No live checks are defined for this area yet.</p>
      )}

      {area.limits.length ? (
        <>
          <h3 className="eyebrow mb-2 mt-5">What it does not say</h3>
          <ul className="list-disc space-y-1.5 pl-5 text-body text-ink">
            {area.limits.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </>
      ) : null}
      <p className="mt-4 text-caption text-muted">Reviewed against the code on {longDate(area.reviewed)}.</p>
    </section>
  );
}
