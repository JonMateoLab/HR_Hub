import Link from "next/link";
import { fte, pct, pp } from "@/lib/format";
import type { Row } from "@/lib/types";

/** Management Level Groups from the most senior down: the order the profile is read in (the table below sorts by FTE). */
export const LEVEL_GROUP_ORDER = ["Accenture Leadership", "Senior Managing Director", "Managing Director", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate"];
const rank = (label: string) => {
  const i = LEVEL_GROUP_ORDER.indexOf(label);
  return i < 0 ? LEVEL_GROUP_ORDER.length : i;
};

/**
 * Chargeability by Management Level Group at a glance: per level its chargeability next to the name, how the FTE are distributed
 * (bar = share of the biggest level) and how far it is from its target in pp (bars share one scale, red to the left, green to the
 * right). The figures are the table's own rows; the table below carries every number, this only draws them.
 *
 * `hrefFor` makes each name a door: the profile is what the eye lands on first, so it has to open the same thing the table under
 * it opens, never be a picture you click on in vain (ADR-0055).
 */
export function LevelProfile({ rows, hrefFor, linkTitle = (label) => `Open ${label}` }: { rows: Row[]; hrefFor?: (label: string) => string | null; linkTitle?: (label: string) => string }) {
  const items = rows
    .filter((r) => !r.label.startsWith("(") && !r.label.startsWith("Total ") && (r.fte ?? 0) > 0)
    .sort((a, b) => rank(a.label) - rank(b.label) || a.label.localeCompare(b.label));
  if (items.length === 0) return null;
  const maxFte = Math.max(...items.map((r) => r.fte));
  const devs = items.map((r) => (r.var_pp === null ? 0 : Math.abs(r.var_pp)));
  const maxDev = Math.max(...devs, 0.1);
  const estimate = items.some((r) => r.goal_source === "dynamic");
  return (
    <figure data-testid="level-profile" className="mb-4 rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="sr-only">FTE distribution and deviation from the target, in percentage points, by Management Level Group</figcaption>
      <table className="w-full border-collapse text-caption">
        <caption className="sr-only">One row per Management Level Group, with its FTE and its deviation from the target</caption>
        <thead>
          <tr className="text-left text-muted">
            <th scope="col" className="pb-2 pr-3 font-medium">Management Level Group</th>
            <th scope="col" className="pb-2 pr-3 font-medium">FTE distribution</th>
            <th scope="col" className="pb-2 font-medium">Deviation vs target (pp)</th>
          </tr>
        </thead>
        <tbody>
          {items.map((r) => {
            const dev = r.var_pp;
            const href = hrefFor?.(r.label) ?? null;
            const w = dev === null ? 0 : (Math.abs(dev) / maxDev) * 100;
            const tone = dev === null || dev === 0 ? "text-muted" : dev < 0 ? "text-negative" : "text-positive";
            return (
              <tr key={r.label} className="border-t border-hairline/70">
                <th scope="row" className="py-2 pr-3 text-left font-medium text-ink">
                  {href ? (
                    <Link href={href} title={linkTitle(r.label)} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
                      {r.label}
                    </Link>
                  ) : (
                    r.label
                  )}
                  <span className="num ml-2 font-normal text-muted">{pct(r.chg).text}</span>
                </th>
                <td className="py-2 pr-3">
                  <div className="flex items-center gap-2">
                    <div aria-hidden="true" className="h-2.5 w-full min-w-[4rem] rounded-sm bg-sunken">
                      <div className="h-2.5 rounded-sm bg-accent" title={`${fte(r.fte).text} FTE · ${pct(r.fte_share).text} of the total`} style={{ width: `${(r.fte / maxFte) * 100}%` }} />
                    </div>
                    <span className="num w-24 shrink-0 whitespace-nowrap text-right text-ink">
                      {fte(r.fte).text} <span className="text-muted">({pct(r.fte_share).text})</span>
                    </span>
                  </div>
                </td>
                <td className="py-2">
                  <div className="flex items-center gap-2">
                    <div aria-hidden="true" className="flex h-2.5 w-full min-w-[5rem] items-stretch">
                      <div className="flex flex-1 justify-end bg-sunken">
                        {dev !== null && dev < 0 ? <div className="rounded-l-sm bg-[#9A8CD6]" title={`${pp(dev).text} against the target`} style={{ width: `${w}%` }} /> : null}
                      </div>
                      <div className="w-px bg-border" />
                      <div className="flex flex-1 bg-sunken">
                        {dev !== null && dev > 0 ? <div className="rounded-r-sm bg-accent" title={`${pp(dev).text} against the target`} style={{ width: `${w}%` }} /> : null}
                      </div>
                    </div>
                    <span className={`num w-20 shrink-0 text-right font-medium ${tone}`}>
                      {dev !== null && dev !== 0 ? <span aria-hidden="true">{dev < 0 ? "▼ " : "▲ "}</span> : null}
                      {dev === null ? "—" : pp(dev).text}
                    </span>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-3 text-caption text-muted">
        The deviation bars share one scale ({pp(Math.max(...devs)).text.replace(/^\+/, "+")} is the longest). The percentage next to each name is its chargeability; the deviation is against its effective target
        {estimate ? ", which below a service is the dynamic one, an estimate (~)" : ""}.
      </p>
    </figure>
  );
}
