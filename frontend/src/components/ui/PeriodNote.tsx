import type { PeriodBasis } from "@/lib/types";

/**
 * Where a period that is NOT in the extract comes from.
 *
 * PTD and QTD are two blocks of columns of the file: nobody has to explain them. The year to date is chained by this
 * portal from the cuts it holds (ADR-0052), so it says so wherever it is read, and it says louder when a closed quarter
 * has no closing cut stored and the figure is therefore short.
 */
export function PeriodNote({ basis }: { basis?: PeriodBasis | null }) {
  if (!basis) return null;
  const short = !basis.complete;
  return (
    <p
      role="note"
      data-testid="period-basis"
      className={`mb-5 max-w-[90ch] rounded-md border px-3 py-2 text-caption ${short ? "border-warning/40 bg-warning/5 text-warning" : "border-hairline bg-sunken text-muted"}`}
    >
      <span className="font-semibold">{basis.period} is calculated here, not reported:</span> {basis.note}
    </p>
  );
}
