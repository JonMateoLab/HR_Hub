import type { ReactNode } from "react";

/** Hero KPI: the one display-scale figure of a page. */
export function KpiHero({ label, value, children, aside }: { label: string; value: ReactNode; children?: ReactNode; aside?: ReactNode }) {
  return (
    <article aria-label={label} className="rounded-2xl border border-hairline bg-surface p-6 shadow-card">
      <div className="flex items-start justify-between gap-2">
        <h3 className="eyebrow">{label}</h3>
        {aside}
      </div>
      <p className="num mt-3 text-display font-semibold leading-none tracking-tight text-ink">{value}</p>
      {children ? <div className="mt-5 space-y-1.5 text-body">{children}</div> : null}
    </article>
  );
}

/** Secondary KPI tile. */
export function KpiTile({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "negative" | "positive" }) {
  const t = tone === "negative" ? "text-negative" : tone === "positive" ? "text-positive" : "text-ink";
  return (
    <article aria-label={label} className="rounded-2xl border border-hairline bg-surface px-5 py-4 shadow-card">
      <h3 className="eyebrow">{label}</h3>
      <p className={`num mt-2 text-title font-semibold ${t}`}>{value}</p>
      {sub ? <div className="mt-1 text-caption text-muted">{sub}</div> : null}
    </article>
  );
}

/** A "label ... value" line of a hero card. */
export function Line({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <span className="text-muted">{label}</span>
      <span className="num text-right">{children}</span>
    </div>
  );
}
