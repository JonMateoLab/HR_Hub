"use client";

import { useEffect, useState } from "react";
import { SNAPSHOT, snapshotIndex } from "@/lib/api";
import { longDate } from "@/lib/format";

/**
 * A published copy says so on every screen, before anyone reads a figure from it.
 *
 * The portal and this frozen copy look the same on purpose, and that is exactly the risk: someone opens a link
 * months from now, sees a chargeability figure and takes it for today's. So the strip names the cut it was taken
 * from and what it cannot do, and it sits above the content rather than in a footer nobody reaches.
 *
 * It renders nothing at all in the live portal, where the engine answers and there is nothing to warn about.
 */
export function SnapshotNotice() {
  const [asOf, setAsOf] = useState<string | null>(null);
  useEffect(() => {
    if (!SNAPSHOT) return;
    let live = true;
    snapshotIndex()
      .then((i) => {
        if (live) setAsOf(i.as_of);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  if (!SNAPSHOT) return null;
  return (
    <aside
      role="note"
      className="mb-5 flex flex-wrap items-baseline gap-x-2 gap-y-1 rounded-md border border-accent/30 bg-accent-soft px-3 py-2 text-caption"
    >
      <span className="font-semibold text-accent">Frozen copy</span>
      <span className="text-ink">{asOf ? `Cut of ${longDate(asOf)}.` : "Cut unknown."}</span>
      <span className="text-muted">
        No engine behind it: a single cut, a fixed set of selections, and no questions. The live portal recalculates; this does not.
      </span>
    </aside>
  );
}
