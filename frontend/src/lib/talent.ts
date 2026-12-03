/** Types of the Talent Acquisition API (``/api/talent/*``) and the filters kept in the URL. */
"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

export interface PosRow {
  label: string;
  open: number;
  frozen: number;
  canceled: number;
  filled: number;
  total: number;
  filled_pct: number | null;
}

export interface PosTable {
  title: string;
  rows: PosRow[];
  remaining: PosRow | null;
  total: PosRow;
  /** Units the portal does not show are inside the total. */
  hidden_inside: boolean;
}

export interface CandRow {
  label: string;
  total: number;
  in_process: number;
  rejected: number;
  declined: number;
  offer_rejected: number;
  committed: number;
  joiners: number;
}

export interface CandTable {
  title: string;
  rows: CandRow[];
  remaining: CandRow | null;
  total: CandRow;
  hidden_inside: boolean;
}

export interface CountRow {
  label: string;
  n: number;
  pct: number | null;
  old?: boolean;
}

export interface FilledPoint {
  key: string;
  label: string;
  joiners: number;
  committed: number;
  total: number;
  pct: number | null;
}

export interface MonthlyPoint {
  key: string;
  label: string;
  /** Positions filled (joiners and committed accepts) by the month they start. */
  closed: number;
  /** Positions of the open requisitions by the month they have to be closed (target start date). */
  due: number;
}

export interface TrendPoint {
  month: string;
  label: string;
  open: number;
  frozen: number;
  filled: number;
  joiners: number;
  in_process: number;
}

export interface RecruitingView {
  month: string;
  month_label: string;
  as_of: string;
  requested: string | null;
  label: string;
  filters: { l1: string | null; l2: string | null; country: string | null; l3: string | null; skill: string | null; level: string | null };
  kpi: {
    open: number;
    open_reqs: number;
    open_overdue: number;
    open_overdue_pct: number | null;
    frozen: number;
    frozen_overdue: number;
    frozen_overdue_pct: number | null;
    canceled: number;
    canceled_pct: number | null;
    filled: number;
    filled_pct: number | null;
    committed: number;
    joiners: number;
    total_positions: number;
  };
  filled_by_month: FilledPoint[];
  monthly: MonthlyPoint[];
  ageing: CountRow[];
  overdue_ageing: CountRow[];
  dims: PosTable[];
  pipeline: {
    kpi: {
      total: number;
      in_process: number;
      in_process_pct: number | null;
      rejected: number;
      rejected_pct: number | null;
      declined: number;
      declined_pct: number | null;
      offers: number;
      offers_pct: number | null;
      offer_rejected: number;
      offer_rejected_pct: number | null;
      committed: number;
      committed_pct: number | null;
      joiners: number;
      joiners_pct: number | null;
    };
    stages: CountRow[];
    reasons: CountRow[];
    sources: CountRow[];
  };
  cand_tables: CandTable[];
  trend: TrendPoint[];
}

export interface TaMeta {
  months: { key: string; label: string }[];
  latest: string | null;
  files: { name: string; month: string; as_of: string; rows: number }[];
}

export interface TaOptions {
  l1: string[];
  l2: string[];
  units: string[];
  countries: string[];
  skills: string[];
  levels: string[];
}

/** The filters of Talent Acquisition, in the URL so every sheet reads the same selection and every link keeps it. */
export const TA_FILTER_KEYS = ["l1", "l2", "unit", "country", "level"] as const;
export type TaFilterKey = (typeof TA_FILTER_KEYS)[number];

export function useTaFilters() {
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const values = {
    l1: search.get("l1"),
    l2: search.get("l2"),
    unit: search.get("unit"),
    country: search.get("country"),
    level: search.get("level"),
  };
  const set = useCallback(
    (changes: Partial<Record<TaFilterKey, string | null>>) => {
      const p = new URLSearchParams(search.toString());
      for (const [k, v] of Object.entries(changes)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      const q = p.toString();
      router.replace(q ? `${pathname}?${q}` : pathname, { scroll: false });
    },
    [router, pathname, search],
  );
  return {
    values,
    /** What the API takes. */
    query: { l1: values.l1, l2: values.l2, l3: values.unit, country: values.country, level: values.level },
    anyCut: !!(values.l1 || values.l2 || values.unit || values.country || values.level),
    set,
  };
}

// ---- Partners sheet (``GET /api/talent/partners``) ----------------------------------------------------------------------
/** Open demand (o), joiners (j) and committed accepts (c), each with its 10K/15K (k) and ExTeam (e) part. */
export interface PartnerFigures {
  o: number;
  ok: number;
  oe: number;
  j: number;
  jk: number;
  je: number;
  c: number;
  ck: number;
  ce: number;
}
export interface EntryMix {
  o: { E: number; A: number; X: number };
  j: { E: number; A: number; X: number };
}
export interface PartnerRow extends PartnerFigures {
  unit: string;
  hidden?: boolean;
  atp: number | null;
  at: number | null;
  entry: EntryMix;
}
export interface PartnerQuarter extends PartnerFigures {
  q: string;
  atp: number | null;
  at: number | null;
  h26: number | null;
  entry: EntryMix;
}
export interface PartnerCoverage {
  unit: string;
  cells: { q: string; atp: number | null; covered: number; open: number }[];
  atp: number | null;
  covered: number;
  open: number;
}
export interface PartnerDetailRow extends PartnerFigures {
  label: string;
  entry: EntryMix;
}
export interface PartnersView {
  month_label: string;
  as_of: string;
  filters: { country: string | null; l1: string | null; l2: string | null; l3: string | null; skill: string | null; level: string | null };
  plan_available: boolean;
  atp_on: boolean;
  kpi: PartnerFigures & { atp: number | null; at: number | null; covered: number };
  by_unit: { rows: PartnerRow[]; total: PartnerRow; hidden_inside: boolean; count: number; shown: number };
  by_quarter: { rows: PartnerQuarter[]; total: PartnerFigures & { q: string; atp: number | null; at: number | null; h26: number | null } };
  coverage: PartnerCoverage[];
  detail: { unit: string; by_l4: PartnerDetailRow[]; by_skill: PartnerDetailRow[] } | null;
  checks: { rows: number; open_no_date: number; open_before_year: number; hired_outside_year: number };
}
