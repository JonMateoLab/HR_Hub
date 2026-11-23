"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { BusinessAlertCard, QualityAlertCard } from "@/components/alerts/AlertCards";
import { Async } from "@/components/ui/Async";
import { Count, EmptyState, Segmented, Tabs } from "@/components/ui/Controls";
import { PageHeader } from "@/components/ui/PageHeader";
import { useCut } from "@/lib/cut";
import { longDate, PERIOD_LABEL } from "@/lib/format";
import type { BusinessAlerts, QualityAlerts, Severity } from "@/lib/types";
import { useApi } from "@/lib/use-api";

type Filter = "ALL" | Severity;

function Note({ children }: { children: React.ReactNode }) {
  return (
    <p role="note" className="mb-4 max-w-[80ch] rounded-md border border-hairline bg-sunken px-4 py-3 text-body text-muted">
      {children}
    </p>
  );
}

export function AlertsPage() {
  const cut = useCut();
  const search = useSearchParams();
  const tab = search.get("tab") === "calidad" ? "calidad" : "negocio";
  const [filter, setFilter] = useState<Filter>("ALL");
  const business = useApi<BusinessAlerts>("/api/cargable/alerts", cut.query);
  const quality = useApi<QualityAlerts>("/api/cargable/quality/alerts", { as_of: cut.asOf });

  const options: { value: Filter; label: string }[] =
    tab === "negocio"
      ? [{ value: "ALL", label: "Todas" }, { value: "ALERTA", label: "ALERTA" }, { value: "REVISAR", label: "REVISAR" }]
      : [{ value: "ALL", label: "Todos" }, { value: "ALERTA", label: "ALERTA" }, { value: "REVISAR", label: "REVISAR" }, { value: "INFO", label: "INFO" }];

  return (
    <>
      <PageHeader
        title="Alertas"
        subtitle="Las de negocio dicen qué nodo está por debajo y por qué. Las de calidad avisan de que un dato puede no significar lo que parece."
        actions={<Segmented<Filter> label="Filtrar por severidad" value={filter} onChange={setFilter} options={options} />}
      />
      <Note>
        <strong className="font-semibold text-ink">Umbrales provisionales.</strong> Se han fijado mirando el histórico real, pero ningún responsable de negocio los ha validado. Una alerta es una invitación a mirar, no un veredicto.
      </Note>
      <Tabs
        label="Tipo de alerta"
        items={[
          { href: cut.href("/alertas"), label: "Negocio", active: tab === "negocio", badge: business.data ? <Count n={business.data.summary.total} /> : undefined },
          { href: cut.href("/alertas", { tab: "calidad" }), label: "Calidad de datos", active: tab === "calidad", badge: quality.data ? <Count n={quality.data.summary.total} /> : undefined },
        ]}
      />

      {tab === "negocio" ? (
        <Async state={business}>
          {(b) => {
            const list = b.alerts.filter((a) => filter === "ALL" || a.severity === filter);
            const skipped = Object.entries(b.summary.rules_not_evaluated);
            return (
              <>
                <p className="mb-4 text-body text-muted">
                  Corte del {longDate(b.as_of)} · {PERIOD_LABEL[cut.period]} · {b.summary.evaluated} comprobaciones sobre los nodos de más de unos pocos FTE.
                  {b.summary.previous_as_of ? ` Comparado con el corte del ${longDate(b.summary.previous_as_of)}.` : ""}
                </p>
                {skipped.length > 0 ? (
                  <Note>No se ha podido evaluar la regla «{skipped.map(([r]) => r).join("», «")}»: {skipped[0]?.[1] === "no previous cut" ? "es el primer corte y no hay uno anterior con el que comparar" : skipped[0]?.[1]}.</Note>
                ) : null}
                {list.length === 0 ? (
                  <EmptyState title="Sin alertas con este filtro" hint="Ningún nodo cruza los umbrales provisionales." />
                ) : (
                  <div className="space-y-4">
                    {list.map((a) => (
                      <BusinessAlertCard key={a.id} alert={a} exploreHref={a.kind === "level" ? undefined : cut.href("/explorar", { path: a.path })} />
                    ))}
                  </div>
                )}
              </>
            );
          }}
        </Async>
      ) : (
        <Async state={quality}>
          {(q) => {
            const list = q.alerts.filter((a) => filter === "ALL" || a.severity === filter);
            const skipped = Object.keys(q.summary.rules_not_evaluated);
            return (
              <>
                <p className="mb-4 text-body text-muted">
                  Corte del {longDate(q.as_of)}.{q.previous_as_of ? ` Comparado con el corte del ${longDate(q.previous_as_of)}.` : ""}
                </p>
                {skipped.length > 0 ? (
                  <Note>Es el primer corte y no hay uno anterior: no se evalúan las comprobaciones que lo comparan con el anterior ({skipped.join(", ")}).</Note>
                ) : null}
                {list.length === 0 ? (
                  <EmptyState title="Sin avisos con este filtro" />
                ) : (
                  <div className="space-y-4">
                    {list.map((a) => (
                      <QualityAlertCard key={a.id} alert={a} />
                    ))}
                  </div>
                )}
              </>
            );
          }}
        </Async>
      )}
    </>
  );
}
