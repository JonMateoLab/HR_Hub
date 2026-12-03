import Link from "next/link";
import { CATEGORY_LABEL, pct } from "@/lib/format";
import { CATEGORY_KEYS, type Categories } from "@/lib/types";

// Series colours of the design tokens, in a fixed order so a category always has the same colour across the portal.
const COLORS: Record<string, string> = {
  BD: "rgb(var(--rgb-accent))",
  "MD&I": "rgb(var(--rgb-series-2))",
  "M&O": "rgb(var(--rgb-series-3))",
  "S&U": "rgb(var(--rgb-series-4))",
  "PD&R": "rgb(var(--rgb-series-5))",
};

/**
 * The non-chargeable time of a node as a share of its available hours: a stacked bar plus a legend with the figures.
 *
 * Con ``hrefFor``, cada categoría de la leyenda lleva a su detalle (dónde están esas horas). Sin él, es solo una cifra.
 */
export function CategoryBar({ categories, reference, scaleMax = 1, hrefFor }: { categories: Categories; reference?: Partial<Categories>; scaleMax?: number; hrefFor?: (key: string) => string }) {
  const parts = CATEGORY_KEYS.map((k) => ({ key: k, value: categories[k] ?? 0 }));
  const total = parts.reduce((a, p) => a + p.value, 0);
  // The full bar stands for `scale` of the available hours: 100 % by default, a smaller scale (0.2 = 20 %) magnifies small
  // segments. It never clips: a selection with more non-chargeable time than the scale stretches the scale to fit.
  const scale = Math.min(Math.max(scaleMax, total), 1);
  const summary = parts.map((p) => `${p.key} ${pct(p.value).text}`).join(", ");
  return (
    <div data-testid="category-bar">
      <div
        role="img"
        aria-label={`Tiempo no cargable, ${pct(total).text} de las horas disponibles: ${summary}`}
        className="flex h-3 w-full overflow-hidden rounded-sm bg-sunken"
      >
        {parts.map((p) => (
          <div key={p.key} style={{ width: `${Math.min((p.value / scale) * 100, 100)}%`, background: COLORS[p.key] }} title={`${CATEGORY_LABEL[p.key]}: ${pct(p.value).text}`} />
        ))}
      </div>
      {scale < 1 ? (
        <p data-testid="category-bar-scale" className="mt-1 text-caption text-muted">
          Escala ampliada: la barra completa representa el {pct(scale).text} de las horas disponibles.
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
                  <Link
                    href={hrefFor(p.key)}
                    title={`${CATEGORY_LABEL[p.key]}: ver dónde están esas horas`}
                    className="font-medium text-ink underline decoration-hairline underline-offset-4 hover:decoration-ink"
                  >
                    {p.key}
                  </Link>
                ) : (
                  <abbr title={CATEGORY_LABEL[p.key]} className="no-underline">
                    {p.key}
                  </abbr>
                )}
              </dt>
              <dd className="num font-medium text-ink">
                {pct(p.value).text}
                {diff !== null && Math.abs(diff) >= 0.05 ? (
                  <span className="ml-1 font-normal text-muted" title="Diferencia con Iberia">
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
