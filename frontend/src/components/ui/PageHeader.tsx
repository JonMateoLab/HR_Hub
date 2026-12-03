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

/**
 * A titled section is a heading over plain content, separated by a hairline, not a box.
 *
 * The heading carries the house purple and a short rule of the same colour: it is the ONLY heading level that does, so a long
 * report reads as a sequence of parts instead of one flat column. The page title above (`PageHeader`) stays in ink, and the
 * figures inside stay in ink too; the accent marks structure, never a value.
 */
export function Section({ title, children, id, flush }: { title: string; children: ReactNode; id?: string; flush?: boolean }) {
  return (
    <section aria-labelledby={id} className={flush ? "mb-8" : "mt-8 border-t border-hairline pt-6"}>
      <h2 id={id} className="mb-4 flex items-center gap-2.5 text-body font-semibold tracking-tight text-accent">
        <span aria-hidden="true" className="h-4 w-[3px] shrink-0 rounded-full bg-accent" />
        {title}
      </h2>
      {children}
    </section>
  );
}
