"use client";

import { SeverityIcon } from "./SeverityBadge";
import { ApiError, ENGINE_DOWN_MESSAGE } from "@/lib/api";

interface Props {
  error: ApiError | null;
  onRetry?: () => void;
}

/** Engine unreachable -> fixed message, never fake data. HTTP errors show the API's own detail. */
export function ErrorState({ error, onRetry }: Props) {
  const down = !error || error.kind === "network";
  return (
    <div role="alert" data-testid="error-state" className="rounded-2xl border border-status-strong/30 bg-surface px-6 py-5 shadow-card">
      <p className="flex items-center gap-2 text-body font-semibold text-ink">
        <SeverityIcon severity="ALERTA" size={14} />
        {down ? ENGINE_DOWN_MESSAGE : `Error del motor${error?.status ? ` (${error.status})` : ""}`}
      </p>
      {down ? (
        <p className="mt-1 max-w-[65ch] text-body text-muted">
          El portal no muestra cifras sin el motor. No se usan datos de ejemplo.
        </p>
      ) : (
        <p className="mt-1 break-words text-body text-ink">{error?.message}</p>
      )}
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 inline-flex h-10 items-center rounded-md border border-border bg-surface px-4 text-body font-medium text-ink transition-transform hover:bg-sunken active:translate-y-px"
        >
          Reintentar
        </button>
      ) : null}
    </div>
  );
}
