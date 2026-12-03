"use client";

/** A select of the left filter column: label above, full width, with an «all» entry. The selected value stays listed even if the
 *  options do not hold it (a link may carry a value the current list does not offer). */
export function FilterSelect({
  label,
  allLabel,
  value,
  options,
  off = false,
  emptyIsNone = false,
  labels,
  onChange,
}: {
  label: string;
  allLabel: string;
  value: string | null;
  options: string[];
  /** Inactive on this sheet. */
  off?: boolean;
  /** A level with nothing below the selection says so instead of offering an empty list. */
  emptyIsNone?: boolean;
  /** What to show for a value when it is not what people read (a segment key). */
  labels?: Record<string, string>;
  onChange: (v: string | null) => void;
}) {
  const known = value === null || options.includes(value);
  const none = emptyIsNone && options.length === 0 && value === null;
  return (
    <label className="flex min-w-0 flex-col gap-0.5 text-[0.6875rem] text-muted">
      {label}
      <select
        aria-label={label}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        disabled={off || none}
        className="h-8 w-full min-w-0 rounded-md border border-border bg-surface px-1.5 text-[0.8125rem] text-ink disabled:cursor-not-allowed disabled:text-muted"
      >
        <option value="">{none ? `No ${label} below` : allLabel}</option>
        {known ? null : <option value={value ?? ""}>{labels?.[value ?? ""] ?? value}</option>}
        {options.map((o) => (
          <option key={o} value={o}>
            {labels?.[o] ?? o}
          </option>
        ))}
      </select>
    </label>
  );
}
