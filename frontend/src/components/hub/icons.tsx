import type { ReactNode } from "react";
import type { ModuleIcon } from "@/lib/modules";

const ICONS: Record<ModuleIcon, ReactNode> = {
  chargeability: (
    <>
      <path d="M3 17l5-6 4 3 7-9" />
      <path d="M15 5h4v4" />
    </>
  ),
  "supply-demand": (
    <>
      <path d="M4 7h9M4 12h6M4 17h9" />
      <path d="M16 6l4 3-4 3M20 15l-4 3" />
    </>
  ),
  "hc-plan": (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 19c0-3.3 2.7-6 6-6s6 2.7 6 6" />
      <path d="M17 8v6M14 11h6" />
    </>
  ),
  learning: (
    <>
      <path d="M3 9l9-4 9 4-9 4-9-4z" />
      <path d="M7 11.5V16c0 1.2 2.2 2.5 5 2.5s5-1.3 5-2.5v-4.5" />
      <path d="M21 9v5" />
    </>
  ),
  attrition: (
    <>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M3 19c0-3.3 2.7-6 6-6s6 2.7 6 6" />
      <path d="M16 12h5" />
      <path d="M19 9.5l2.5 2.5-2.5 2.5" />
    </>
  ),
  "talent-acquisition": (
    <>
      <circle cx="10" cy="10" r="6" />
      <path d="M15 15l5 5" />
      <path d="M8 10l1.5 1.5L12.5 8" />
    </>
  ),
};

export function ModuleGlyph({ name, className = "size-6" }: { name: ModuleIcon; className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

/** Chargeability by cut (solid) against its target (dashed), on one shared scale. */
