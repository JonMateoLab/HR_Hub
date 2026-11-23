import type { ReactNode } from "react";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-title font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle ? <p className="mt-1 max-w-[65ch] text-body text-muted">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </header>
  );
}

/** A titled section is a heading over plain content, separated by a hairline, not a box. */
export function Section({ title, children, id, flush }: { title: string; children: ReactNode; id?: string; flush?: boolean }) {
  return (
    <section aria-labelledby={id} className={flush ? "mb-8" : "mt-8 border-t border-hairline pt-6"}>
      <h2 id={id} className="mb-4 text-body font-semibold text-ink">
        {title}
      </h2>
      {children}
    </section>
  );
}
