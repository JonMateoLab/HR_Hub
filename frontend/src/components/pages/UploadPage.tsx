"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type ChangeEvent } from "react";
import { apiFetch } from "@/lib/api";
import { fte, hours, longDate, pct, pp } from "@/lib/format";
import type { DqCheck, PublishResult, StagedCut } from "@/lib/types";
import { Button } from "@/components/ui/Button";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { PageHeader } from "@/components/ui/PageHeader";
import { SeverityIcon } from "@/components/ui/SeverityBadge";

const STATUS_LABEL: Record<DqCheck["status"], string> = { fail: "FALLO", warn: "AVISO", ok: "OK" };

function Checks({ checks, title }: { checks: DqCheck[]; title: string }) {
  if (checks.length === 0) return null;
  return (
    <div>
      <h3 className="eyebrow mb-2">{title}</h3>
      <ul className="space-y-1.5">
        {checks.map((c) => (
          <li key={c.id} className="flex gap-2 text-caption">
            <SeverityIcon severity={c.status === "fail" ? "ALERTA" : "REVISAR"} size={12} />
            <span>
              <span className="font-medium text-ink">{STATUS_LABEL[c.status]}</span>{" "}
              <code className="text-muted">{c.id}</code> — <span className="text-muted">{c.detail}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Seconds({ timings }: { timings: Record<string, number> }) {
  const entries = Object.entries(timings).filter(([k]) => k !== "total");
  const total = timings.total;
  if (total === undefined) return null;
  return (
    <p className="text-caption text-muted">
      <strong className="num text-ink">{total.toFixed(1)} s</strong> en leer y validar el fichero
      {entries.length ? ` (${entries.map(([k, v]) => `${k.replace(/_/g, " ")} ${v.toFixed(1)} s`).join(" · ")})` : ""}
    </p>
  );
}

/** The cuadre: everything you should look at BEFORE a figure reaches anyone. */
function Cuadre({ cut, onPublish, onDiscard, busy }: { cut: StagedCut; onPublish: () => void; onDiscard: () => void; busy: boolean }) {
  return (
    <section aria-label="Cuadre del corte" className="space-y-5 rounded-2xl border border-hairline bg-surface p-5 shadow-card">
      <header>
        <h2 className="text-body font-semibold text-ink">
          Corte del {longDate(cut.as_of)} · <span className="font-normal text-muted">{cut.source_file}</span>
        </h2>
        <p className="mt-0.5 text-caption text-muted">
          {cut.rows_source?.toLocaleString("es-ES")} filas leídas · {cut.leaf_nodes} nodos · sha256{" "}
          {cut.sha256?.slice(0, 16)}…
        </p>
        <div className="mt-1">
          <Seconds timings={cut.timings_s} />
        </div>
      </header>

      {/* nothing is visible in the portal yet, and that must be unmistakable */}
      <p className="rounded-xl border border-hairline bg-sunken px-3 py-2 text-caption text-muted">
        Este corte <strong className="text-ink">todavía no se ve en el portal</strong>. Revisa el cuadre y publícalo solo
        si cuadra.
      </p>

      <div className="grid gap-4 sm:grid-cols-2">
        {Object.values(cut.headline).map((h) => (
          <div key={h.period} className="rounded-xl border border-hairline p-4">
            <h3 className="eyebrow">{h.period}</h3>
            <p className="num mt-1 text-title font-semibold text-ink">{pct(h.chg).text}</p>
            <p className="text-caption text-muted">
              objetivo {pct(h.goal).text} <GoalBadge source={h.goal_source} /> · <Delta value={h.var_pp} />
            </p>
            <p className="mt-1 text-caption text-muted">
              <span className="num">{fte(h.fte).text}</span> FTE · <span className="num">{hours(h.chg_hrs).text}</span>{" "}
              cargadas de <span className="num">{hours(h.std_hrs).text}</span> · <Delta value={h.mon_var_kusd} unit="kusd" />
            </p>
          </div>
        ))}
      </div>

      {cut.vs_previous ? (
        <div>
          <h3 className="eyebrow mb-2">Frente al corte publicado anterior ({longDate(cut.vs_previous.as_of)})</h3>
          <ul className="space-y-1 text-caption">
            {Object.entries(cut.vs_previous.periods).map(([period, d]) => (
              <li key={period} className="text-muted">
                <span className="font-medium text-ink">{period}</span>: FTE{" "}
                <span className="num">{fte(d.fte_before).text}</span> → <span className="num">{fte(d.fte_after).text}</span>{" "}
                ({fte(d.fte_delta).defined && (d.fte_delta ?? 0) >= 0 ? "+" : ""}
                <span className="num">{fte(d.fte_delta).text}</span>) · cargable{" "}
                <span className="num">{pct(d.chg_before).text}</span> → <span className="num">{pct(d.chg_after).text}</span>{" "}
                (<span className="num">{pp(d.chg_delta_pp).text}</span>)
              </li>
            ))}
          </ul>
          {cut.vs_previous.units_appeared.length || cut.vs_previous.units_gone.length ? (
            <p className="mt-2 text-caption text-muted">
              {cut.vs_previous.units_appeared.length ? (
                <>
                  Unidades nuevas: <strong className="text-ink">{cut.vs_previous.units_appeared.join(", ")}</strong>.{" "}
                </>
              ) : null}
              {cut.vs_previous.units_gone.length ? (
                <>
                  Ya no aparecen: <strong className="text-ink">{cut.vs_previous.units_gone.join(", ")}</strong>.
                </>
              ) : null}
            </p>
          ) : (
            <p className="mt-2 text-caption text-muted">Las mismas unidades que el corte anterior.</p>
          )}
        </div>
      ) : (
        <p className="text-caption text-muted">No hay un corte publicado anterior con el que comparar.</p>
      )}

      {cut.replaces ? (
        <p className="rounded-xl border border-status-strong/30 bg-sunken px-3 py-2 text-caption text-ink">
          Ya hay un corte publicado del {longDate(cut.replaces.as_of)} ({cut.replaces.source_file}). Al publicar, este
          lo sustituye.
        </p>
      ) : null}

      <Checks checks={cut.blocking} title="Fallos que impiden publicar" />
      <Checks checks={cut.warnings} title="Avisos (no impiden publicar)" />

      <footer className="flex flex-wrap items-center gap-3 border-t border-hairline pt-4">
        <Button onClick={onPublish} disabled={busy || !cut.can_publish}>
          {cut.can_publish ? "Publicar este corte" : "No se puede publicar"}
        </Button>
        <Button variant="secondary" onClick={onDiscard} disabled={busy}>
          Descartar
        </Button>
        {!cut.can_publish ? (
          <span className="text-caption text-negative">
            Hay comprobaciones de calidad fallidas: el motor no publica un corte así.
          </span>
        ) : null}
      </footer>
    </section>
  );
}

export function UploadPage() {
  const router = useRouter();
  const [staged, setStaged] = useState<StagedCut[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<PublishResult | null>(null);

  const refresh = async () => {
    try {
      const r = await apiFetch<{ staged: StagedCut[] }>("/api/cargable/loads/staged");
      setStaged(r.staged);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se ha podido leer el área de preparación.");
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const cut = await apiFetch<StagedCut>("/api/cargable/loads/staged", { method: "POST", body: form });
      setStaged((s) => [...s.filter((x) => x.staged_id !== cut.staged_id), cut]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se ha podido leer el fichero.");
    } finally {
      setBusy(false);
    }
  };

  const publish = async (id: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch<PublishResult>(`/api/cargable/loads/staged/${id}/publish`, { method: "POST" });
      setDone(res);
      await refresh();
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se ha podido publicar.");
    } finally {
      setBusy(false);
    }
  };

  const discard = async (id: string) => {
    setBusy(true);
    try {
      await apiFetch(`/api/cargable/loads/staged/${id}`, { method: "DELETE" });
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Cargar un corte"
        subtitle="Sube el extracto quincenal y mira el cuadre antes de que lo vea nadie. Subir no es publicar: un corte solo pasa al portal cuando lo publicas, y nunca si falla una comprobación de calidad."
      />

      <section aria-label="Subir fichero" className="mb-6 rounded-2xl border border-dashed border-border bg-surface p-5">
        <label className="flex flex-wrap items-center gap-3 text-body">
          <span className="font-medium text-ink">Fichero Detalle_Cargable_*.xlsx</span>
          <input
            type="file"
            accept=".xlsx"
            disabled={busy}
            onChange={(e) => void onFile(e)}
            className="text-body text-muted file:mr-3 file:h-9 file:cursor-pointer file:rounded-md file:border file:border-border file:bg-sunken file:px-3 file:text-body file:font-medium file:text-ink"
          />
        </label>
        <p className="mt-2 text-caption text-muted">
          Se lee y se valida en esta máquina. Nada sale de aquí. Un fichero de ~6 MB tarda unos 15 segundos en leerse.
        </p>
        {busy ? (
          <p role="status" className="mt-2 text-caption text-muted">
            Leyendo y validando el fichero…
          </p>
        ) : null}
      </section>

      {error ? (
        <p role="alert" className="mb-6 rounded-2xl border border-status-strong/30 bg-surface px-5 py-4 text-body text-ink">
          {error}
        </p>
      ) : null}

      {done ? (
        <p className="mb-6 rounded-2xl border border-hairline bg-surface px-5 py-4 text-body text-ink shadow-card">
          Publicado el corte del <strong>{longDate(done.as_of)}</strong>
          {done.alerts !== null ? <> y calculadas sus {done.alerts} alertas</> : null}
          {done.timings_s.total !== undefined ? (
            <>
              {" "}
              en <span className="num">{done.timings_s.total.toFixed(1)} s</span>
            </>
          ) : null}
          . Ya se ve en el resto del portal: elígelo en el selector de corte de la cabecera.
        </p>
      ) : null}

      {staged.length === 0 && !busy ? (
        <p className="text-body text-muted">No hay ningún corte en preparación.</p>
      ) : null}

      <div className="space-y-6">
        {staged.map((c) => (
          <Cuadre
            key={c.staged_id}
            cut={c}
            busy={busy}
            onPublish={() => void publish(c.staged_id)}
            onDiscard={() => void discard(c.staged_id)}
          />
        ))}
      </div>
    </>
  );
}
