import { SEVERITY_LABEL } from "@/lib/format";
import type { Severity } from "@/lib/types";

/**
 * Severity glyphs are never directional arrows (arrows are reserved for deltas).
 * ALERTA = filled octagon with "!", REVISAR = outline circle with "!", INFO = outline circle with "i".
 * currentColor, decorative: the text label always travels with it.
 */
export function SeverityIcon({ severity, size = 12 }: { severity: Severity; size?: number }) {
  const common = { width: size, height: size, viewBox: "0 0 16 16", fill: "none", "aria-hidden": true as const, focusable: false as const };
  if (severity === "ALERTA") {
    return (
      <svg {...common}>
        <path d="M5.2 1.5h5.6L14.5 5.2v5.6l-3.7 3.7H5.2L1.5 10.8V5.2z" fill="currentColor" />
        <path d="M8 4.6v4.1M8 10.6v.9" stroke="rgb(var(--rgb-status-strong))" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
    );
  }
  if (severity === "REVISAR") {
    return (
      <svg {...common} stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
        <circle cx="8" cy="8" r="6.25" />
        <path d="M8 4.8v3.8M8 10.7v.7" />
      </svg>
    );
  }
  return (
    <svg {...common} stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
      <circle cx="8" cy="8" r="6.25" />
      <path d="M8 7.2v3.9M8 4.8v.7" />
    </svg>
  );
}

/** ALERTA = solid ink, REVISAR = ink outline, INFO = quiet outline. Never colour only: icon + uppercase text. */
const STYLE: Record<Severity, string> = {
  ALERTA: "border-status-strong bg-status-strong text-status-on-strong",
  REVISAR: "border-status-mid bg-surface text-status-mid",
  INFO: "border-hairline bg-surface text-muted",
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      data-testid="severity-badge"
      className={`inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-[0.6875rem] font-semibold tracking-wide ${STYLE[severity]}`}
    >
      <SeverityIcon severity={severity} />
      {SEVERITY_LABEL[severity]}
    </span>
  );
}
