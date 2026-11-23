/** Small "?" with a native tooltip; focusable so keyboard and screen-reader users get the same explanation. */
export function Hint({ text, label = "Explicación" }: { text: string; label?: string }) {
  return (
    <span
      role="img"
      tabIndex={0}
      title={text}
      aria-label={`${label}: ${text}`}
      data-testid="hint"
      className="inline-flex size-4 shrink-0 cursor-help items-center justify-center rounded-full border border-border text-[0.625rem] font-semibold leading-none text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
    >
      ?
    </span>
  );
}

/** Quiet marker for a node whose figures differ from the reference PRD because the PRD relabels Book1 by hand (F-06). */
export function ReclassMarker({ kpi, unitText }: { kpi: string; unitText: string }) {
  return (
    <span
      data-testid="reclass-marker"
      title={`El PRD re-etiqueta a mano esta fila respecto a Book1 (K-061); ${kpi} difiere en ${unitText} frente al PRD. Fuente oficial de etiquetas pendiente de decidir.`}
      className="ml-2 whitespace-nowrap rounded-sm border border-hairline px-1.5 py-0.5 text-[0.6875rem] font-normal text-muted"
    >
      Reclasificado respecto al PRD · {unitText}
    </span>
  );
}
