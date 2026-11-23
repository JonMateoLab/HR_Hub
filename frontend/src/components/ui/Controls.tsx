import Link from "next/link";
import type { ReactNode } from "react";

/** Two-or-three-way toggle (PTD/QTD...). Buttons with aria-pressed: the state is announced, not only coloured. */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string; title?: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-md border border-border bg-surface p-0.5">
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            title={o.title}
            aria-pressed={on}
            onClick={() => onChange(o.value)}
            className={`h-8 rounded-sm px-3 text-body font-medium transition-colors ${on ? "bg-accent text-on-accent" : "text-muted hover:bg-sunken hover:text-ink"}`}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** Link tabs: each tab is a real URL (shareable, back button works). */
export function Tabs({ items, label }: { items: { href: string; label: string; active: boolean; badge?: ReactNode }[]; label: string }) {
  return (
    <nav aria-label={label} className="mb-5 flex flex-wrap gap-x-1 border-b border-hairline">
      {items.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          aria-current={t.active ? "page" : undefined}
          className={`-mb-px inline-flex items-center gap-2 border-b-2 px-3 py-2 text-body font-medium ${
            t.active ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink"
          }`}
        >
          {t.label}
          {t.badge}
        </Link>
      ))}
    </nav>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div data-testid="empty-state" className="rounded-2xl border border-dashed border-border bg-surface px-6 py-8">
      <p className="text-body font-semibold text-ink">{title}</p>
      {hint ? <p className="mt-1 max-w-[65ch] text-body text-muted">{hint}</p> : null}
    </div>
  );
}

/** A small count chip for tabs and headings. */
export function Count({ n }: { n: number }) {
  return <span className="num rounded-full bg-sunken px-1.5 text-caption font-medium text-muted">{n}</span>;
}
