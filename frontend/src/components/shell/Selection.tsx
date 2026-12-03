"use client";

import { usePathname } from "next/navigation";
import { useCut } from "@/lib/cut";
import { deeperThan, FILTER_KEYS, NO_FILTERS, useFilters, type FilterKey } from "@/lib/filters";

/** What each filter is called when it is said out loud, at the top of the sheet. */
export const FILTER_LABEL: Record<FilterKey, string> = {
  country: "Country",
  l3: "Service",
  l4: "Org Unit L4",
  l5: "Org Unit L5",
  l6: "Org Unit L6",
  level: "Level group",
};

/** Sheets that answer each question on its own and do not cut by the selection: saying what is filtered there would lie. */
const INACTIVE = ["/chargeability/ask"];

/**
 * What you are looking at, said once and at the top of every Chargeability sheet.
 *
 * The filters live in the left column, where a chosen service is one line of a select among five others: you click
 * «Digital Core» in a table, the page reloads with other figures and nothing on it is called Digital Core. This bar is
 * the answer: the selection in plain words, each piece with its own cross to take it off, and the name of what you are
 * reading when there is no filter at all («Total Iberia»).
 */
export function SelectionBar() {
  const cut = useCut();
  const pathname = usePathname();
  const { values, any } = useFilters();
  if (INACTIVE.some((p) => pathname.startsWith(p))) return null;
  // taking off an Org Unit also takes off the ones below it: their options only exist inside it
  const remove = (key: FilterKey) =>
    cut.update({ [key]: null, ...(key === "country" || key === "level" ? {} : Object.fromEntries(deeperThan(key).map((k) => [k, null]))) });
  return (
    <nav aria-label="Current selection" data-testid="selection-bar" className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-2">
      <span className="eyebrow">You are looking at</span>
      {any ? (
        <>
          {FILTER_KEYS.filter((k) => values[k]).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => remove(k)}
              title={`Remove the ${FILTER_LABEL[k]} filter: ${values[k]}`}
              className="inline-flex items-center gap-1.5 rounded-full border border-accent/30 bg-accent-soft py-1 pl-3 pr-2.5 text-body text-ink hover:border-accent/60"
            >
              <span className="text-caption font-semibold uppercase tracking-wide text-accent">{FILTER_LABEL[k]}</span>
              <span className="font-medium">{values[k]}</span>
              <span aria-hidden="true" className="text-muted">
                ✕
              </span>
            </button>
          ))}
          <button type="button" onClick={() => cut.update({ ...NO_FILTERS })} className="text-caption text-muted underline-offset-4 hover:text-ink hover:underline">
            Clear all
          </button>
        </>
      ) : (
        <span className="inline-flex items-center rounded-full border border-hairline bg-sunken px-3 py-1 text-body font-medium text-ink">Total Iberia</span>
      )}
    </nav>
  );
}
