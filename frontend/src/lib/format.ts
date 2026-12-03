import type { GoalSource, Severity } from "./types";

/** Spanish number formats. Unicode minus, tabular figures are applied by the `num` class at the component. */
const MINUS = "−";

function fmt(x: number, digits: number, signed = false): string {
  const s = new Intl.NumberFormat("es-ES", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    useGrouping: "always",
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(x);
  return s.replace("-", MINUS);
}

export const isNum = (x: number | null | undefined): x is number => typeof x === "number" && Number.isFinite(x);

/** Value text plus a flag so callers can colour/arrow it. `null` is an honest dash, never a zero. */
export interface Formatted {
  text: string;
  negative: boolean;
  positive: boolean;
  defined: boolean;
}

function out(text: string, x: number | null | undefined): Formatted {
  return { text, negative: isNum(x) && x < 0, positive: isNum(x) && x > 0, defined: isNum(x) };
}

export const DASH = "—";

/** 0.857 -> "85,7 %" */
export function pct(x: number | null | undefined, digits = 1): Formatted {
  return isNum(x) ? out(`${fmt(x * 100, digits)} %`, x) : out(DASH, null);
}

/** Percentage points, signed: "+0,8 pp" / "−0,4 pp". */
export function pp(x: number | null | undefined, digits = 1): Formatted {
  return isNum(x) ? out(`${fmt(x, digits, true)} pp`, x) : out(DASH, null);
}

/** Monetized variance in $K, signed. */
export function kusd(x: number | null | undefined, digits = 1): Formatted {
  return isNum(x) ? out(`${fmt(x, digits, true)} $K`, x) : out(DASH, null);
}

export function fte(x: number | null | undefined, digits = 0): Formatted {
  return isNum(x) ? out(fmt(x, digits), x) : out(DASH, null);
}

export function hours(x: number | null | undefined): Formatted {
  return isNum(x) ? out(`${fmt(x, 0)} h`, x) : out(DASH, null);
}

export function signed(x: number | null | undefined, digits = 1): Formatted {
  return isNum(x) ? out(fmt(x, digits, true), x) : out(DASH, null);
}

/** "2026-11-15" -> "15 nov 2026" */
export function longDate(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" })
    .format(d)
    .replace(/\./g, "");
}

/** "2026-11-15" -> "15 nov" (axis ticks) */
export function shortDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", timeZone: "UTC" }).format(d).replace(/\./g, "");
}

export const PERIOD_LABEL = { PTD: "Period to date (PTD)", QTD: "Quarter to date (QTD)", YTD: "Year to date (YTD)" } as const;
export const PERIOD_SHORT = { PTD: "PTD", QTD: "QTD", YTD: "YTD" } as const;

export const GOAL_SOURCE_LABEL: Record<GoalSource, string> = {
  official: "official",
  dynamic: "dynamic",
  none: "no target",
};

export const GOAL_SOURCE_HELP: Record<GoalSource, string> = {
  official: "Official FY27 target, reported by the source for the total and for each service.",
  dynamic:
    "Dynamic target: the source's own, weighted by available hours. Below service level it is an estimate (average error of 0.07 pp).",
  none: "There is no target for this node: no variance is calculated or made up.",
};

export const SEVERITY_LABEL: Record<Severity, string> = { ALERTA: "ALERT", REVISAR: "REVIEW", INFO: "INFO" };

/** English list with "and": ["a","b","c"] -> "a, b and c" */
export function listEn(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/** Label of a non-chargeable category, as the report calls it. */
export const CATEGORY_LABEL: Record<string, string> = {
  BD: "Business development (BD)",
  "MD&I": "Marketing, development and innovation (MD&I)",
  "M&O": "Management and operations (M&O)",
  "S&U": "Suspended and unassigned (S&U)",
  "PD&R": "Professional development and recruiting (PD&R)",
};
