import Link from "next/link";
import { CategoryBar } from "@/components/ui/CategoryBar";
import { CATEGORY_KEYS, type Categories, type CategoryKey } from "@/lib/types";
import { CATEGORY_LABEL, fte as fmtFte, pct, pp } from "@/lib/format";

/** La categoría que más se separa de la referencia: la frase que convierte «va mal» en «va mal por esto». */
function worstGap(categories: Categories, reference: Categories): { key: CategoryKey; diff: number } | null {
  let best: { key: CategoryKey; diff: number } | null = null;
  for (const key of CATEGORY_KEYS) {
    const now = categories[key];
    const ref = reference[key];
    if (typeof now !== "number" || typeof ref !== "number") continue;
    const diff = (now - ref) * 100;
    if (!best || diff > best.diff) best = { key, diff };
  }
  return best && best.diff >= 0.5 ? best : null;
}

/** El movimiento de una categoría dentro del propio corte, frente al periodo anterior (estimado). */
function biggestMove(categories: Categories, previous: Categories): { key: CategoryKey; diff: number } | null {
  let best: { key: CategoryKey; diff: number } | null = null;
  for (const key of CATEGORY_KEYS) {
    const now = categories[key];
    const before = previous?.[key];
    if (typeof now !== "number" || typeof before !== "number") continue;
    const diff = (now - before) * 100;
    if (!best || Math.abs(diff) > Math.abs(best.diff)) best = { key, diff };
  }
  return best && Math.abs(best.diff) >= 0.5 ? best : null;
}

/**
 * A dónde van las horas que no se cargan, comparado con el total de Iberia.
 *
 * El déficit dice CUÁNTO falta; esto dice DE QUÉ está hecho, que es lo que cambia la conversación: en el corte del
 * 15/11 a Supply Chain le sobra formación (PD&R +3,3 pp), a Finance banquillo (S&U +5,3 pp) y a Song ausencia
 * (+4,0 pp). Sin la referencia, «S&U 6,3 %» no dice nada.
 *
 * La ausencia va aparte a propósito: está FUERA de la base de horas disponibles (no es un trozo del 100 %, es
 * capacidad que ese periodo no existió), así que mezclarla con las demás daría un reparto que no suma.
 */
export function HoursGo({
  categories,
  prevCategories,
  absencePct,
  benchFte,
  reference,
  referenceLabel = "Total Iberia",
  compact = false,
  hrefFor,
}: {
  categories: Categories;
  prevCategories?: Categories;
  absencePct?: number | null;
  benchFte?: number | null;
  reference?: Categories;
  referenceLabel?: string;
  compact?: boolean;
  /** Dónde está el detalle de una categoría («BD», «S&U», «Ausencia»). Sin él, las cifras no llevan a ningún sitio. */
  hrefFor?: (key: string) => string;
}) {
  const gap = reference ? worstGap(categories, reference) : null;
  const move = prevCategories ? biggestMove(categories, prevCategories) : null;
  return (
    <div>
      <CategoryBar categories={categories} reference={reference} scaleMax={0.2} hrefFor={hrefFor} />
      {gap || move ? (
        <p className={`mt-2 max-w-[80ch] ${compact ? "text-caption" : "text-body"} text-muted`}>
          {gap ? (
            <>
              Frente a {referenceLabel} le sobra{" "}
              <strong className="text-ink">
                {CATEGORY_LABEL[gap.key]} ({pp(gap.diff).text})
              </strong>
              .
            </>
          ) : null}
          {move ? (
            <>
              {gap ? " " : ""}
              Frente al periodo anterior, <strong className="text-ink">{CATEGORY_LABEL[move.key] ?? move.key}</strong>{" "}
              {move.diff > 0 ? "sube" : "baja"} <span className="num text-ink">{pp(move.diff).text}</span> (estimado).
            </>
          ) : null}
        </p>
      ) : null}
      {typeof absencePct === "number" || typeof benchFte === "number" ? (
        <dl className={`mt-3 grid gap-x-6 gap-y-1 sm:grid-cols-2 ${compact ? "text-caption" : "text-body"}`}>
          {typeof benchFte === "number" ? (
            <div className="flex items-baseline gap-2">
              <dt className="text-muted">Capacidad sin asignar</dt>
              <dd className="num font-semibold text-ink">
                {hrefFor ? (
                  <Link href={hrefFor("S&U")} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
                    {fmtFte(benchFte).text} FTE
                  </Link>
                ) : (
                  `${fmtFte(benchFte).text} FTE`
                )}
                <span className="ml-1 font-normal text-muted">equivalentes (S&amp;U)</span>
              </dd>
            </div>
          ) : null}
          {typeof absencePct === "number" ? (
            <div className="flex items-baseline gap-2">
              <dt className="text-muted">Ausencia</dt>
              <dd className="num font-semibold text-ink">
                {hrefFor ? (
                  <Link href={hrefFor("Ausencia")} className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
                    {pct(absencePct).text}
                  </Link>
                ) : (
                  pct(absencePct).text
                )}
                <span className="ml-1 font-normal text-muted">de las horas disponibles, fuera de la base</span>
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </div>
  );
}
