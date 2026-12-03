import { fte as fteFmt, isNum, pct, pp } from "@/lib/format";
import type { Row } from "@/lib/types";

/**
 * El escalafón de un vistazo: cuánta gente hay en cada Management Level Group y cuánto se separa cada uno de su
 * objetivo. Son dos medidas de escalas distintas (personas y puntos porcentuales), así que son DOS gráficos que
 * comparten las filas, nunca dos ejes en el mismo: el orden de las filas es el del escalafón (lo fija el motor), no el
 * tamaño, para que se lea como lo que es.
 *
 * Ninguna cifra se calcula aquí: las barras son la misma fila que la tabla de debajo, y cada barra lleva su número al
 * lado (el color nunca es la única información).
 */
export function LevelProfile({ rows, dimensionLabel = "Management Level Group" }: { rows: Row[]; dimensionLabel?: string }) {
  const people = rows.filter((r) => (r.fte ?? 0) > 0);
  if (people.length === 0) return null;
  const totalFte = people.reduce((a, r) => a + (r.fte ?? 0), 0);
  const maxShare = Math.max(...people.map((r) => (r.fte ?? 0) / (totalFte || 1)));
  const maxGap = Math.max(...people.map((r) => Math.abs(r.var_pp ?? 0)), 0.5);

  return (
    <figure data-testid="level-profile" className="mb-4 rounded-2xl border border-hairline bg-surface p-4 shadow-card">
      <figcaption className="sr-only">
        Distribución de FTE y desvío frente al objetivo, en puntos porcentuales, por {dimensionLabel}
      </figcaption>
      <table className="w-full border-collapse text-caption">
        <caption className="sr-only">Una fila por {dimensionLabel}, con su FTE y su desvío frente al objetivo</caption>
        <thead>
          <tr className="text-left text-muted">
            <th scope="col" className="pb-2 pr-3 font-medium">
              {dimensionLabel}
            </th>
            <th scope="col" className="pb-2 pr-3 font-medium">
              Distribución de FTE
            </th>
            <th scope="col" className="pb-2 font-medium">
              Desvío vs objetivo (pp)
            </th>
          </tr>
        </thead>
        <tbody>
          {people.map((r) => {
            const share = (r.fte ?? 0) / (totalFte || 1);
            const gap = r.var_pp;
            const width = (Math.abs(gap ?? 0) / maxGap) * 100;
            return (
              <tr key={r.label} className="border-t border-hairline/70">
                <th scope="row" className="py-2 pr-3 text-left font-medium text-ink">
                  {r.label}
                  {isNum(r.chg) ? <span className="num ml-2 font-normal text-muted">{pct(r.chg).text}</span> : null}
                </th>
                <td className="py-2 pr-3">
                  <div className="flex items-center gap-2">
                    <div aria-hidden="true" className="h-2.5 w-full min-w-[4rem] rounded-sm bg-sunken">
                      <div
                        className="h-2.5 rounded-sm bg-accent"
                        style={{ width: `${(share / (maxShare || 1)) * 100}%` }}
                        title={`${fteFmt(r.fte).text} FTE · ${pct(share).text} del total`}
                      />
                    </div>
                    <span className="num w-24 shrink-0 whitespace-nowrap text-right text-ink">
                      {fteFmt(r.fte).text} <span className="text-muted">({pct(share).text})</span>
                    </span>
                  </div>
                </td>
                <td className="py-2">
                  <div className="flex items-center gap-2">
                    <div aria-hidden="true" className="flex h-2.5 w-full min-w-[5rem] items-stretch">
                      <div className="flex flex-1 justify-end bg-sunken">
                        {isNum(gap) && gap < 0 ? (
                          <div className="rounded-l-sm bg-negative" style={{ width: `${width}%` }} title={`${pp(gap).text} frente al objetivo`} />
                        ) : null}
                      </div>
                      <div className="w-px bg-border" />
                      <div className="flex flex-1 bg-sunken">
                        {isNum(gap) && gap > 0 ? (
                          <div className="rounded-r-sm bg-positive" style={{ width: `${width}%` }} title={`${pp(gap).text} frente al objetivo`} />
                        ) : null}
                      </div>
                    </div>
                    <span className={`num w-16 shrink-0 text-right font-medium ${isNum(gap) && gap < 0 ? "text-negative" : isNum(gap) && gap > 0 ? "text-positive" : "text-muted"}`}>
                      <span aria-hidden="true">{isNum(gap) && gap < 0 ? "▼ " : isNum(gap) && gap > 0 ? "▲ " : ""}</span>
                      {pp(gap).text}
                    </span>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-3 text-caption text-muted">
        Las barras de desvío están a la misma escala entre sí ({pp(maxGap).text} es la más larga). El porcentaje junto a cada
        nombre es su chargeability; el desvío es frente a su objetivo efectivo, que por debajo de servicio es el dinámico (~).
      </p>
    </figure>
  );
}
