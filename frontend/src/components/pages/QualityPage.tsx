"use client";

import Link from "next/link";
import { Async } from "@/components/ui/Async";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { useCut } from "@/lib/cut";
import { longDate } from "@/lib/format";
import type { IngestCheck, QualityReport } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const STATUS: Record<IngestCheck["status"], { label: string; cls: string }> = {
  ok: { label: "OK", cls: "border-hairline text-muted" },
  warn: { label: "AVISO", cls: "border-status-mid text-status-mid" },
  fail: { label: "FALLO", cls: "border-status-strong bg-status-strong text-status-on-strong" },
};

const columns: Column<IngestCheck>[] = [
  {
    key: "status",
    header: "Estado",
    render: (c) => <span className={`inline-block rounded-sm border px-1.5 py-0.5 text-[0.6875rem] font-semibold ${STATUS[c.status].cls}`}>{STATUS[c.status].label}</span>,
    sort: (c) => ({ fail: 0, warn: 1, ok: 2 })[c.status],
  },
  { key: "id", header: "Comprobación", render: (c) => <code className="text-caption">{c.id}</code>, sort: (c) => c.id },
  { key: "detail", header: "Detalle", render: (c) => <span className="max-w-[80ch] text-body">{c.detail}</span> },
];

/** The raw report of the ingest: what was read, how many rows, and the checks the load had to pass. */
export function QualityPage() {
  const cut = useCut();
  const report = useApi<QualityReport>("/api/cargable/quality", { as_of: cut.asOf });
  return (
    <>
      <PageHeader title="Calidad de la carga" subtitle="Qué se leyó del fichero y qué comprobaciones pasó antes de dar ninguna cifra. Es una consulta técnica, no una vista oficial: no está en el menú y se llega desde el pie." />
      <Async state={report}>
        {(r) => (
          <>
            <dl className="grid grid-cols-2 gap-4 rounded-2xl border border-hairline bg-surface p-5 shadow-card md:grid-cols-4">
              {[
                ["Fichero", r.manifest.source_file ?? "—"],
                ["Corte", longDate(r.manifest.as_of[0])],
                ["Filas leídas", new Intl.NumberFormat("es-ES", { useGrouping: "always" }).format(r.manifest.rows_source)],
                ["Hechos (hoja × periodo)", new Intl.NumberFormat("es-ES", { useGrouping: "always" }).format(r.manifest.rows_fact)],
                ["Nodos de la organización", String(r.manifest.leaf_nodes)],
                ["Huella (sha256)", r.manifest.sha256.slice(0, 12)],
                ["Motor", r.manifest.engine_version],
                ["Resultado", `${r.dq.summary.fail} fallos · ${r.dq.summary.warn} avisos · ${r.dq.summary.ok} OK`],
              ].map(([k, v]) => (
                <div key={k}>
                  <dt className="eyebrow">{k}</dt>
                  <dd className="num mt-1 break-words text-body font-medium text-ink">{v}</dd>
                </div>
              ))}
            </dl>
            <Section title="Comprobaciones de la ingesta">
              <DataTable caption="Comprobaciones de calidad de la carga" rows={r.dq.checks} rowKey={(c) => c.id} columns={columns} initialSort={{ key: "status", dir: "asc" }} minWidth="min-w-[44rem]" />
              <p className="mt-3 text-body text-muted">
                Los avisos con umbral, la causa y la evidencia están en{" "}
                <Link className="font-medium text-accent underline underline-offset-4" href={cut.href("/alertas", { tab: "calidad" })}>
                  Alertas · Calidad de datos
                </Link>
                .
              </p>
            </Section>
          </>
        )}
      </Async>
    </>
  );
}
