import Link from "next/link";
import type { ReactNode } from "react";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { ScrollX } from "@/components/ui/ScrollX";
import { SeverityBadge } from "@/components/ui/SeverityBadge";
import { CATEGORY_LABEL, DASH, fte, pct, pp, signed } from "@/lib/format";
import type { BusinessAlert, QualityAlert } from "@/lib/types";

const KIND_LABEL = { service: "Servicio", unit: "Unidad", level: "Management Level Group" } as const;

function Chip({ children }: { children: ReactNode }) {
  return <span className="rounded-sm border border-hairline px-1.5 py-px text-caption text-muted">{children}</span>;
}

/** The figures behind an alert, as a quiet definition list. */
function Facts({ items }: { items: { label: string; value: ReactNode }[] }) {
  return (
    <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1.5 text-body">
      {items.map((i) => (
        <div key={i.label} className="flex items-baseline gap-1.5">
          <dt className="text-caption text-muted">{i.label}</dt>
          <dd className="num">{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function BusinessAlertCard({ alert: a, exploreHref }: { alert: BusinessAlert; exploreHref?: string }) {
  const top = a.cause.top_children;
  const cat = a.cause.category;
  const prev = a.cause_prev;
  return (
    <article data-testid="business-alert" className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
      <header className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={a.severity} />
        <h3 className="text-body font-semibold text-ink">
          {exploreHref && a.kind !== "level" ? (
            <Link href={exploreHref} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
              {a.label}
            </Link>
          ) : (
            a.label
          )}
        </h3>
        <Chip>{KIND_LABEL[a.kind]}</Chip>
        {a.hits.map((h) => (
          <Chip key={h.rule}>{h.rule_name}</Chip>
        ))}
      </header>
      <Facts
        items={[
          { label: "Chargeability", value: pct(a.chg).text },
          { label: "Objetivo", value: <span className="inline-flex items-center gap-1.5">{pct(a.goal).text}<GoalBadge source={a.goal_source} /></span> },
          { label: "vs objetivo", value: <Delta value={a.var_pp} /> },
          { label: "Monetizada", value: <Delta value={a.mon_var_kusd} unit="kusd" /> },
          { label: "FTE", value: fte(a.fte).text },
        ]}
      />
      <p className="mt-3 max-w-[75ch] text-body text-ink">{a.action}</p>
      {a.hits.length > 1 ? (
        <ul className="mt-2 space-y-1 text-caption text-muted">
          {a.hits.map((h) => (
            <li key={h.rule}>
              <span className="font-medium text-ink">{h.rule_name}:</span> {h.reason}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-caption text-muted">{a.hits[0]?.reason}</p>
      )}
      {/* El ruido PROPIO del nodo. No cambia el umbral (siguen siendo provisionales): dice si el salto es excepcional
          para EL, que es lo que un umbral unico para todos no puede distinguir. */}
      {a.noise && a.noise.sigma_pp !== null ? (
        <p className="mt-1 text-caption text-muted">
          Este nodo se mueve <span className="num">±{a.noise.sigma_pp.toFixed(1).replace(".", ",")} pp</span> de un corte al siguiente
          {a.noise.last_step_pp !== null ? (
            <>
              {" "}
              y el último salto ha sido <span className="num">{pp(a.noise.last_step_pp).text}</span>
              {a.noise.within_noise === true ? (
                <strong className="text-ink">, dentro de lo que le es habitual</strong>
              ) : a.noise.within_noise === false ? (
                <strong className="text-ink">, por encima de lo que le es habitual</strong>
              ) : null}
            </>
          ) : null}
          {a.noise.cuts ? ` (medido sobre ${a.noise.cuts} cortes).` : "."}
        </p>
      ) : null}
      {top.length > 0 || cat || prev ? (
        <details className="mt-3 border-t border-hairline pt-3">
          <summary className="cursor-pointer text-body font-medium text-ink">Causa</summary>
          <div className="mt-3 grid gap-5 md:grid-cols-2">
            {top.length > 0 ? (
              <div>
                <h4 className="eyebrow mb-1.5">Quién aporta más a la desviación</h4>
                <ul className="divide-y divide-hairline text-body">
                  {top.map((c) => (
                    <li key={c.label} className="flex items-baseline justify-between gap-3 py-1.5">
                      <span>{c.label}</span>
                      <span className="num text-right">
                        <Delta value={c.mon_var_kusd} unit="kusd" />
                        {c.share_of_node !== null ? <span className="ml-2 text-caption text-muted">{pct(c.share_of_node, 0).text} del nodo</span> : null}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {cat ? (
              <div>
                <h4 className="eyebrow mb-1.5">Tiempo no cargable por encima de Iberia</h4>
                <p className="text-body">
                  <span className="font-medium">{CATEGORY_LABEL[cat.category] ?? cat.category}</span>:{" "}
                  <span className="num">{pct(cat.pct).text}</span> frente a <span className="num">{pct(cat.ref_pct).text}</span> en Iberia (
                  <span className="num">{signed(cat.diff_pp).text} pp</span>).
                </p>
              </div>
            ) : null}
            {prev ? (
              <div className="md:col-span-2">
                <h4 className="eyebrow mb-1.5">Frente al corte anterior ({prev.prev_as_of})</h4>
                <p className="text-body">
                  Pasa de <span className="num">{pct(prev.prev_chg).text}</span> a <span className="num">{pct(a.chg).text}</span>.
                </p>
                {prev.top_children.length > 0 ? (
                  <ul className="mt-1 divide-y divide-hairline text-body">
                    {prev.top_children.map((c) => (
                      <li key={c.label} className="flex items-baseline justify-between gap-3 py-1.5">
                        <span>{c.label}</span>
                        <span className="num text-right">
                          <Delta value={c.var_prev_pp} />
                          <span className="ml-2 text-caption text-muted">{signed(c.hours_delta, 0).text} h</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {prev.category ? (
                  <p className="mt-1 text-caption text-muted">
                    Sube el tiempo de {CATEGORY_LABEL[prev.category.category] ?? prev.category.category}: {pct(prev.category.prev_pct).text} → {pct(prev.category.pct).text} ({pp(prev.category.diff_pp).text}).
                  </p>
                ) : null}
              </div>
            ) : null}
          </div>
        </details>
      ) : null}
    </article>
  );
}

/** Evidence is whatever the check measured: tables for lists of rows, a definition list for the rest. Technical, collapsed. */
function formatAny(v: unknown): string {
  if (v === null || v === undefined) return DASH;
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : new Intl.NumberFormat("es-ES", { maximumFractionDigits: 4 }).format(v);
  if (typeof v === "boolean") return v ? "sí" : "no";
  if (Array.isArray(v)) return v.map(formatAny).join(", ") || DASH;
  if (typeof v === "object") return Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k}: ${formatAny(x)}`).join(" · ");
  return String(v);
}

export function EvidenceView({ evidence }: { evidence: Record<string, unknown> }) {
  const entries = Object.entries(evidence);
  return (
    <div className="space-y-3">
      {entries.map(([k, v]) => {
        const rows = Array.isArray(v) && v.length > 0 && v.every((x) => x && typeof x === "object" && !Array.isArray(x)) ? (v as Record<string, unknown>[]) : null;
        if (rows) {
          const cols = Object.keys(rows[0] ?? {});
          return (
            <div key={k}>
              <h4 className="eyebrow mb-1">{k}</h4>
              <ScrollX>
                <table className="w-full text-caption">
                  <thead>
                    <tr>
                      {cols.map((c) => (
                        <th key={c} scope="col" className="px-2 py-1 text-left font-semibold text-muted">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i} className="border-t border-hairline">
                        {cols.map((c) => (
                          <td key={c} className="num whitespace-nowrap px-2 py-1">
                            {formatAny(r[c])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollX>
            </div>
          );
        }
        return (
          <div key={k} className="flex flex-wrap items-baseline gap-x-2 text-caption">
            <span className="eyebrow">{k}</span>
            <span className="num">{formatAny(v)}</span>
          </div>
        );
      })}
    </div>
  );
}

export function QualityAlertCard({ alert: a }: { alert: QualityAlert }) {
  return (
    <article data-testid="quality-alert" className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
      <header className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={a.severity} />
        <h3 className="text-body font-semibold text-ink">{a.rule_name}</h3>
        <Chip>{a.period}</Chip>
        {a.key ? <Chip>{a.key}</Chip> : null}
      </header>
      <p className="mt-3 max-w-[75ch] text-body text-ink">{a.message}</p>
      <details className="mt-3 border-t border-hairline pt-3">
        <summary className="cursor-pointer text-body font-medium text-ink">Evidencia</summary>
        <div className="mt-3">
          <EvidenceView evidence={a.evidence} />
          <p className="mt-3 text-caption text-muted">
            Valor medido: <span className="num">{formatAny(a.value)}</span> ({a.unit}). Regla <code>{a.rule}</code>, umbrales provisionales.
          </p>
        </div>
      </details>
    </article>
  );
}
