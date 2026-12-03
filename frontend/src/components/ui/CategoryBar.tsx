import Link from "next/link";
import { CATEGORY_LABEL, pct } from "@/lib/format";
import { CATEGORY_KEYS, type Categories } from "@/lib/types";

// One colour per category, the same everywhere in the portal (tokens.css: the pattern of the demo's hours bar).
export const COLORS: Record<string, string> = {
  BD: "rgb(var(--rgb-cat-bd))",
  "MD&I": "rgb(var(--rgb-cat-mdi))",
  "M&O": "rgb(var(--rgb-cat-mo))",
  "S&U": "rgb(var(--rgb-cat-su))",
  "PD&R": "rgb(var(--rgb-cat-pdr))",
  Absence: "rgb(var(--rgb-faint))", // absence is outside the base of available hours: a neutral colour, not one of the five
};

/** The non-chargeable time of a node as a share of its available hours: a stacked bar plus a legend with the figures. */
export function CategoryBar({
  categories,
  reference,
  scaleMax,
  hrefFor,
}: {
  categories: Categories;
  reference?: Partial<Categories>;
  /** Share of the available hours the FULL bar stands for. Left out, it is the selection's own non-chargeable total, so
   *  the bar always comes out full and the small segments are read at their largest; the caption says what it is worth. */
  scaleMax?: number;
  /** When given, every category (its bar segment, its name and its figure) links to the page where its hours are. */
  hrefFor?: (key: string) => string;
}) {
  const parts = CATEGORY_KEYS.map((k) => ({ key: k, value: categories[k] ?? 0 }));
  const total = parts.reduce((a, p) => a + p.value, 0);
  // The full bar stands for `scale` of the available hours. Without `scaleMax` that is the total itself: the bar fits the
  // selection instead of a fixed 20 % that left it two thirds empty. A given `scaleMax` is a floor, never a ceiling: a
  // selection with more non-chargeable time than the scale stretches it to fit, so the bar never clips (ADR-0053).
  const scale = Math.min(Math.max(scaleMax ?? 0, total), 1) || 1;
  const summary = parts.map((p) => `${p.key} ${pct(p.value).text}`).join(", ");
  return (
    <div data-testid="category-bar">
      <div
        role="img"
        aria-label={`Non-chargeable time, ${pct(total).text} of the available hours: ${summary}`}
        className="flex h-3 w-full overflow-hidden rounded-sm bg-sunken"
      >
        {parts.map((p) => {
          const style = { width: `${Math.min((p.value / scale) * 100, 100)}%`, background: COLORS[p.key] };
          const title = `${CATEGORY_LABEL[p.key]}: ${pct(p.value).text}`;
          return hrefFor ? (
            <Link key={p.key} href={hrefFor(p.key)} style={style} title={`${title} · see where these hours are`} aria-label={`${title}: see where these hours are`} />
          ) : (
            <div key={p.key} style={style} title={title} />
          );
        })}
      </div>
      {scale < 1 ? (
        <p data-testid="category-bar-scale" className="mt-1 text-caption text-muted">
          Scale fitted to this selection: the full bar is {pct(scale).text} of the available hours, which is all the time it does not
          charge.
        </p>
      ) : null}
      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-caption sm:grid-cols-5">
        {parts.map((p) => {
          const ref = reference?.[p.key];
          const diff = typeof ref === "number" ? (p.value - ref) * 100 : null;
          return (
            <div key={p.key}>
              <dt className="flex items-center gap-1.5 text-muted">
                <span aria-hidden="true" className="inline-block size-2 rounded-sm" style={{ background: COLORS[p.key] }} />
                {hrefFor ? (
                  <Link href={hrefFor(p.key)} title={`${CATEGORY_LABEL[p.key]}: see where these hours are`} className="underline decoration-hairline underline-offset-4 hover:text-ink hover:decoration-ink">
                    {p.key}
                  </Link>
                ) : (
                  <abbr title={CATEGORY_LABEL[p.key]} className="no-underline">
                    {p.key}
                  </abbr>
                )}
              </dt>
              <dd className="num font-medium text-ink">
                {hrefFor ? (
                  <Link href={hrefFor(p.key)} title="See where these hours are" className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
                    {pct(p.value).text}
                  </Link>
                ) : (
                  pct(p.value).text
                )}
                {diff !== null && Math.abs(diff) >= 0.05 ? (
                  <span className="ml-1 font-normal text-muted" title="Difference from Iberia">
                    ({diff > 0 ? "+" : "−"}
                    {Math.abs(diff).toFixed(1).replace(".", ",")} pp)
                  </span>
                ) : null}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}
