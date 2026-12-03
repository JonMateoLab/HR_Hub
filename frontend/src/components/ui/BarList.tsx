import { n0 } from "@/lib/hcplan";
import { pct } from "@/lib/format";

export interface BarItem {
  label: string;
  value: number;
  /** 0-1 share to print next to the figure. */
  share?: number | null;
  color?: string;
}

/** A list of horizontal bars (label, bar, figure and share), all drawn to the same scale. Always followed by its figures as text. */
export function BarList({ title, note, items, color = "#5E46B4", labelWidth = "w-40" }: { title: string; note?: string; items: BarItem[]; color?: string; labelWidth?: string }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <figure className="rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="mb-3 flex items-baseline justify-between gap-2">
        <span className="text-body font-semibold text-ink">{title}</span>
        {note ? <span className="text-caption text-muted">{note}</span> : null}
      </figcaption>
      {items.length === 0 ? (
        <p className="text-body text-muted">Nothing to show for this selection.</p>
      ) : (
        <ul className="space-y-1.5">
          {items.map((i) => (
            <li key={i.label} className="flex items-center gap-2 text-caption">
              <span className={`${labelWidth} shrink-0 truncate text-right text-muted`} title={i.label}>
                {i.label}
              </span>
              <span className="relative h-4 min-w-0 flex-1" aria-hidden="true">
                <span className="absolute inset-y-0 left-0 rounded-sm" style={{ width: `${Math.max(i.value ? 1 : 0, (100 * i.value) / max)}%`, backgroundColor: i.color ?? color }} />
              </span>
              <span className="num w-24 shrink-0 text-ink">
                <b className="font-semibold">{n0(i.value)}</b>
                {i.share != null ? <span className="text-muted"> · {pct(i.share).text}</span> : null}
              </span>
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}
