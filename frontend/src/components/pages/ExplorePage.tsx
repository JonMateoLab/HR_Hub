"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { rowColumns } from "@/components/tables/rowColumns";
import { Async } from "@/components/ui/Async";
import { CategoryBar } from "@/components/ui/CategoryBar";
import { DataTable } from "@/components/ui/DataTable";
import { LevelProfile } from "@/components/charts/LevelProfile";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { Hint } from "@/components/ui/Hint";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader } from "@/components/ui/PageHeader";
import { PerimetroNoAplica } from "@/components/shell/Perimetro";
import { SidePanel } from "@/components/ui/SidePanel";
import { useCut } from "@/lib/cut";
import { fte, longDate, pct, PERIOD_LABEL } from "@/lib/format";
import type { DimensionView, Row, RowsView, TreeView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const VIEWS = [
  { key: "org", label: "Organización", help: "El árbol de unidades: servicio, unidad y subunidades, hasta el último nivel." },
  { key: "level", label: "Management Level Group", help: "Los seis grupos, de Accenture Leadership a Associate, para toda Iberia." },
  { key: "country", label: "País", help: "España, Portugal y Andorra." },
  { key: "mgmt_level", label: "Management Level", help: "El career level del propio dato (5-Associate Director, 11-Analyst...), de Senior MD al CL más bajo." },
  { key: "job_family", label: "Job Family", help: "Las familias de puestos." },
  { key: "industry", label: "Industria", help: "La industria asignada; «Not Assigned» son las personas sin industria." },
] as const;
type ViewKey = (typeof VIEWS)[number]["key"];

const SEP = " > ";

function Breadcrumb({ path, hrefFor }: { path: string; hrefFor: (p: string) => string }) {
  const parts = path ? path.split(SEP) : [];
  const crumbs = [{ label: "Iberia", path: "" }, ...parts.map((p, i) => ({ label: p, path: parts.slice(0, i + 1).join(SEP) }))];
  return (
    <nav aria-label="Ruta en la organización" className="mb-4 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-body">
      {crumbs.map((c, i) => {
        const last = i === crumbs.length - 1;
        return (
          <span key={c.path || "root"} className="flex items-center gap-1.5">
            {last ? (
              <span aria-current="page" className="font-semibold text-ink">
                {c.label}
              </span>
            ) : (
              <Link href={hrefFor(c.path)} className="text-muted underline decoration-hairline underline-offset-4 hover:text-ink hover:decoration-ink">
                {c.label}
              </Link>
            )}
            {last ? null : <span aria-hidden="true" className="text-faint">›</span>}
          </span>
        );
      })}
    </nav>
  );
}

function NodeSummary({ row, hrefFor }: { row: Row; hrefFor?: (key: string) => string }) {
  return (
    <section aria-label={`Resumen de ${row.label}`} className="mb-6 space-y-4">
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <KpiTile label="Chargeability" value={pct(row.chg).text} sub={<GoalBadge source={row.goal_source} />} />
        <KpiTile label="Objetivo" value={pct(row.goal).text} sub={<span>vs objetivo: <Delta value={row.var_pp} /></span>} />
        <KpiTile label="FTE" value={fte(row.fte).text} sub={row.fte_share !== null && row.fte_share < 1 ? `${pct(row.fte_share).text} de la plantilla del nodo` : undefined} />
        <KpiTile label="Monetizada" value={<Delta value={row.mon_var_kusd} unit="kusd" />} sub="frente al objetivo dinámico" />
      </div>
      <div className="rounded-2xl border border-hairline bg-surface p-5 shadow-card">
        <h3 className="eyebrow mb-3">Tiempo no cargable</h3>
        <CategoryBar categories={row.categories} scaleMax={0.2} hrefFor={hrefFor} />
      </div>
    </section>
  );
}

export function ExplorePage() {
  const cut = useCut();
  const search = useSearchParams();
  const raw = search.get("view");
  const view: ViewKey = VIEWS.find((v) => v.key === raw)?.key ?? "org";
  const path = search.get("path") ?? "";
  const isDim = view !== "org" && view !== "level";

  const tree = useApi<TreeView>(view === "org" ? "/api/cargable/tree" : null, { ...cut.query, path });
  const level = useApi<RowsView>(view === "level" ? "/api/cargable/views/level" : null, cut.query);
  const dim = useApi<DimensionView>(isDim ? "/api/cargable/views/dimension" : null, { ...cut.query, dim: view, path });

  const hrefFor = (v: ViewKey, p: string) => cut.href("/explorar", { view: v === "org" ? null : v, path: v === "level" ? null : p || null });
  const current = VIEWS.find((v) => v.key === view);

  return (
    <>
      {/* La lente vive en el lateral, con el periodo y el corte: todo lo que elige QUÉ se mira, en el mismo sitio. */}
      <SidePanel>
        <section aria-label="Cortes de análisis" className="border-t border-hairline pt-4">
          <p className="eyebrow mb-2">Cortar por</p>
          <div className="flex flex-wrap gap-1.5">
            {VIEWS.map((v) => (
              <Link
                key={v.key}
                href={hrefFor(v.key, path)}
                aria-current={v.key === view ? "page" : undefined}
                title={v.help}
                className="pill pill-choice"
              >
                {v.label}
              </Link>
            ))}
          </div>
          {current ? <p className="mt-2 text-caption text-muted">{current.help}</p> : null}
        </section>
      </SidePanel>

      <PageHeader title={`Explorar · ${current?.label ?? ""}`} subtitle={`${PERIOD_LABEL[cut.period]}. Baja por la organización o corta cualquier nodo por país, Management Level Group, Management Level, job family o industria.`} />
      <PerimetroNoAplica que="el árbol se recorre por unidad; para cortar por nivel o país con el perímetro puesto, usa Foco." />
      {view !== "level" ? <Breadcrumb path={path} hrefFor={(p) => hrefFor(view, p)} /> : null}

      {view === "org" ? (
        <Async state={tree}>
          {(t) => (
            <>
              <NodeSummary row={t.node} hrefFor={(key) => cut.href("/horas", { cat: key, path: path || null })} />
              <DataTable
                caption={`Unidades dentro de ${t.path || "Iberia"}`}
                rows={t.children}
                rowKey={(r) => r.path ?? r.label}
                initialSort={{ key: "fte", dir: "desc" }}
                emptyText="Este nodo no tiene unidades por debajo."
                columns={rowColumns({
                  firstHeader: "Unidad",
                  period: cut.period,
                  first: (r) =>
                    r.direct ? (
                      <span className="inline-flex items-center gap-1.5 text-muted">
                        <span className="italic">(directos)</span>
                        <Hint text="Personas asignadas directamente a este nodo, no a una subunidad. Así las filas suman siempre el total del nodo." />
                      </span>
                    ) : r.has_children ? (
                      <Link href={hrefFor("org", r.path ?? "")} className="font-medium underline decoration-hairline underline-offset-4 hover:decoration-ink">
                        {r.label}
                      </Link>
                    ) : (
                      <span>{r.label}</span>
                    ),
                })}
              />
              <p className="mt-3 text-caption text-muted">
                Corte del {longDate(t.as_of)}. «~» marca cifras estimadas: el objetivo dinámico y el anterior por debajo de servicio no son valores exactos de la fuente.
              </p>
            </>
          )}
        </Async>
      ) : null}

      {view === "level" ? (
        <Async state={level}>
          {(v) => (
            <>
              {v.total ? <NodeSummary row={v.total} hrefFor={(key) => cut.href("/horas", { cat: key })} /> : null}
              <LevelProfile rows={v.rows} />
              <DataTable
                caption="Management Level Group"
                rows={v.rows}
                total={v.total ?? null}
                rowKey={(r) => r.label}
                columns={rowColumns({ firstHeader: "Management Level Group", period: cut.period, first: (r) => <span>{r.label}</span> })}
              />
              <p className="mt-3 text-caption text-muted">El corte por Management Level Group es de toda Iberia; para ver un servicio por nivel usa el árbol de organización. Las filas van en orden de escalafón, no por tamaño.</p>
            </>
          )}
        </Async>
      ) : null}

      {isDim ? (
        <Async state={dim}>
          {(d) => (
            <>
              <NodeSummary row={d.node} hrefFor={(key) => cut.href("/horas", { cat: key, path: path || null })} />
              <DataTable
                caption={`${d.dimension_label} dentro de ${d.path || "Iberia"}`}
                rows={d.rows}
                rowKey={(r) => r.label}
                columns={rowColumns({ firstHeader: d.dimension_label, period: cut.period, first: (r) => <span>{r.label}</span> })}
              />
              <p className="mt-3 max-w-[80ch] text-caption text-muted">
                Para este corte no existe objetivo oficial: se usa el dinámico (~), que es una estimación. «(sin dato)» agrupa a quien no tiene el campo informado, para que las filas sumen siempre el nodo.
                {path ? " Estás viendo solo el nodo seleccionado." : ""}
              </p>
            </>
          )}
        </Async>
      ) : null}
    </>
  );
}
