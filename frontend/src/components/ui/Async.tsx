"use client";

import type { ReactNode } from "react";
import type { ApiState } from "@/lib/use-api";
import { ErrorState } from "./ErrorState";
import { PageSkeleton, Skeleton } from "./Skeleton";

/**
 * One way to render a request: skeleton while loading, the engine's own error with a retry, never invented data.
 * `compact` swaps the page skeleton for a short block, for sections inside a page.
 */
export function Async<T>({ state, compact = false, children }: { state: ApiState<T>; compact?: boolean; children: (data: T) => ReactNode }) {
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (state.loading || state.data === null) {
    return compact ? (
      <div role="status" aria-busy="true" className="space-y-2">
        <span className="sr-only">Cargando…</span>
        <Skeleton className="h-6 w-1/3" />
        <Skeleton className="h-24" />
      </div>
    ) : (
      <PageSkeleton />
    );
  }
  return <>{children(state.data)}</>;
}
