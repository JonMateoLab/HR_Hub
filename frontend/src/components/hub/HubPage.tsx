"use client";

import Link from "next/link";
import { ModuleGlyph } from "@/components/hub/icons";
import { Wordmark } from "@/components/shell/Wordmark";
import { MODULES, LIVE_COUNT, type HrModule } from "@/lib/modules";
import { longDate, pct, pp } from "@/lib/format";
import {
  dn0,
  n0,
  type EvolutionView as HcEvolution,
  type SegmentsView,
} from "@/lib/hcplan";
import type { AttritionView } from "@/lib/attrition";
import type { RecruitingView } from "@/lib/talent";
import type { EvolutionView, Summary } from "@/lib/types";
import { SnapshotNotice } from "@/components/ui/SnapshotNotice";
import { useApi } from "@/lib/use-api";

function Sparkline({
  values,
  goals,
}: {
  values: number[];
  goals: (number | null)[];
}) {
  if (values.length < 2) return null;
  const w = 120;
  const h = 40;
  const pad = 3;
  const all = [...values, ...goals.filter((g): g is number => g !== null)];
  const lo = Math.min(...all);
  const span = Math.max(...all) - lo || 1;
  const x = (i: number) => pad + (i * (w - 2 * pad)) / (values.length - 1);
  const y = (v: number) => h - pad - ((v - lo) / span) * (h - 2 * pad);
  const path = (xs: (number | null)[]) =>
    xs.reduce<string>(
      (d, v, i) =>
        v === null
          ? d
          : d +
            (d && !d.endsWith("|") ? "L" : "M") +
            x(i).toFixed(1) +
            " " +
            y(v).toFixed(1),
      "",
    );
  const lastV = values[values.length - 1] ?? 0;
  return (
    <svg
      viewBox={"0 0 " + w + " " + h}
      className="order-2 mt-2 h-8 w-28 shrink-0"
      role="img"
      aria-label="Chargeability trend by cut, with its target"
      preserveAspectRatio="none"
    >
      {goals.some((g) => g !== null) ? (
        <path
          d={path(goals)}
          fill="none"
          stroke="rgb(var(--rgb-muted))"
          strokeWidth="1.5"
          strokeDasharray="3 3"
          vectorEffect="non-scaling-stroke"
        />
      ) : null}
      <path
        d={path(values)}
        fill="none"
        stroke="rgb(var(--rgb-accent))"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
      />
      <circle
        cx={x(values.length - 1)}
        cy={y(lastV)}
        r="3"
        fill="rgb(var(--rgb-accent))"
      />
    </svg>
  );
}

const COUNTRIES = ["Spain", "Portugal"] as const;

/** One country's figure on a card: read from the same API as the big figure, with the country added; a dash while it loads or if it fails. */
function CountryValue<T>({
  path,
  query,
  pick,
}: {
  path: string;
  query: Record<string, string | null>;
  pick: (d: T) => React.ReactNode;
}) {
  const r = useApi<T>(path, query);
  const v = r.data ? pick(r.data) : null;
  return <span className="num font-medium text-ink">{v ?? "—"}</span>;
}

/** Spain and Portugal, under the big figure of a card. */
function CountryLine<T>({
  path,
  query,
  pick,
}: {
  path: string;
  query: Record<string, string | null>;
  pick: (d: T) => React.ReactNode;
}) {
  return (
    <p className="order-1 mt-1.5 flex flex-wrap items-baseline justify-center gap-x-4 text-caption text-muted">
      {COUNTRIES.map((c) => (
        <span key={c} className="inline-flex items-baseline gap-1.5">
          {c}
          <CountryValue<T>
            path={path}
            query={{ ...query, country: c }}
            pick={pick}
          />
        </span>
      ))}
    </p>
  );
}

/** Live figure on the Chargeability card: the latest PTD, or nothing at all if the API is not there (the card still works). */
function ChargeabilityFigure() {
  const summary = useApi<Summary>("/api/cargable/summary", { period: "PTD" });
  const evo = useApi<EvolutionView>("/api/cargable/evolution", {
    period: "PTD",
  });
  const pts = (evo.data?.points ?? []).filter((p) => typeof p.chg === "number");
  const series = pts.map((p) => p.chg as number);
  const goals = pts.map((p) => (typeof p.goal === "number" ? p.goal : null));
  const total = summary.data?.total;
  if (summary.error) return null;
  if (!total)
    return <div className="skeleton mt-3 h-7 w-40" aria-hidden="true" />;
  const gap = total.var_pp;
  return (
    <div className="mt-2 flex flex-col items-center">
      <div className="contents">
        <p className="flex flex-col items-center gap-1">
          <span className="flex flex-wrap items-baseline justify-center gap-x-2 gap-y-1">
            <span className="num text-[1.2rem] font-semibold leading-none tracking-tight text-ink">
              {pct(total.chg).text}
            </span>
            {gap !== null && (
              <span
                className={
                  "num rounded-full px-2 py-0.5 text-caption font-medium " +
                  (gap >= 0
                    ? "bg-positive/10 text-positive"
                    : "bg-negative/10 text-negative")
                }
              >
                {pp(gap).text} vs goal
              </span>
            )}
          </span>
          <span className="text-caption text-muted">
            PTD · {longDate(summary.data?.as_of)}
          </span>
        </p>
        <Sparkline values={series} goals={goals} />
      </div>
      <CountryLine<{
        headline: { PTD: { chg: number | null; var_pp: number | null } };
      }>
        path="/api/cargable/report"
        query={{ period: "PTD" }}
        pick={(d) => {
          const t = d.headline.PTD;
          const gap = t.var_pp;
          return (
            <>
              {pct(t.chg).text}
              {gap !== null && (
                <span
                  className={
                    "ml-1 font-normal " +
                    (gap >= 0 ? "text-positive" : "text-negative")
                  }
                >
                  {pp(gap).text}
                </span>
              )}
            </>
          );
        }}
      />
    </div>
  );
}

/** Live figure on the HC Plan card: headcount at the end of the plan year, against the year before, and its trajectory. */
function HcPlanFigure() {
  const seg = useApi<SegmentsView>("/api/hcplan/segments");
  const evo = useApi<HcEvolution>("/api/hcplan/evolution", { segment: "MU" }); // the home page shows Org Unit L2 = SPP only (the MU), not the five segments added up
  const total = seg.data?.rows.find((r) => r.key === "MU");
  if (seg.error) return null;
  if (!total)
    return <div className="skeleton mt-3 h-7 w-40" aria-hidden="true" />;
  const d = total.cur.end - total.prior.end;
  const series = (evo.data?.points ?? []).map((p) => p.end);
  return (
    <div className="mt-2 flex flex-col items-center">
      <div className="contents">
        <p className="flex flex-col items-center gap-1">
          <span className="flex flex-wrap items-baseline justify-center gap-x-2 gap-y-1">
            <span className="num text-[1.2rem] font-semibold leading-none tracking-tight text-ink">
              {n0(total.cur.end)}
            </span>
            <span
              className={
                "num rounded-full px-2 py-0.5 text-caption font-medium " +
                (d >= 0
                  ? "bg-positive/10 text-positive"
                  : "bg-negative/10 text-negative")
              }
            >
              {dn0(d)} vs {seg.data?.meta.prior_label}
            </span>
          </span>
          <span className="text-caption text-muted">
            End of {seg.data?.meta.fy_label} (plan)
          </span>
        </p>
        <Sparkline values={series} goals={series.map(() => null)} />
      </div>
      <CountryLine<HcEvolution>
        path="/api/hcplan/evolution"
        query={{ segment: "MU" }}
        pick={(d) => {
          const last = d.points[d.points.length - 1];
          return last ? n0(last.end) : null;
        }}
      />
    </div>
  );
}

const CLOSED = "#5E46B4"; // dark purple: closed each month
const OPENED = "#9A8CD6"; // light purple: open positions, in the month they are due

/** Mini bars by month: positions closed (dark green) next to the open positions due that month (light green). */
function MiniBars({
  points,
}: {
  points: { label: string; closed: number; due: number }[];
}) {
  if (points.length < 1) return null;
  const w = 128;
  const h = 40;
  const gap = 5;
  const n = points.length;
  const slot = (w - gap * (n - 1)) / n;
  const bw = slot / 2;
  const max = Math.max(...points.flatMap((p) => [p.closed, p.due]), 1);
  const bar = (v: number) => Math.max(v ? 2 : 0, (v / max) * (h - 2));
  return (
    <svg
      viewBox={"0 0 " + w + " " + h}
      className="order-2 mt-2 h-8 w-28 shrink-0"
      role="img"
      aria-label={
        "By month, positions closed and open positions due: " +
        points
          .map((p) => `${p.label} closed ${p.closed}, due ${p.due}`)
          .join("; ")
      }
      preserveAspectRatio="none"
    >
      {points.map((p, i) => (
        <g key={p.label} transform={`translate(${i * (slot + gap)} 0)`}>
          <rect
            x={0}
            y={h - bar(p.closed)}
            width={bw}
            height={bar(p.closed)}
            rx="1.5"
            fill={CLOSED}
          />
          <rect
            x={bw}
            y={h - bar(p.due)}
            width={bw}
            height={bar(p.due)}
            rx="1.5"
            fill={OPENED}
          />
        </g>
      ))}
    </svg>
  );
}

/** Live figure on the Talent Acquisition card: open demand (positions) and, by month, what closed and what is due. */
function TalentFigure() {
  const rec = useApi<RecruitingView>("/api/talent/recruiting", { l2: "SPP" }); // Org Unit L2 = SPP only
  if (rec.error) return null;
  const k = rec.data?.kpi;
  if (!k || !rec.data)
    return <div className="skeleton mt-3 h-7 w-40" aria-hidden="true" />;
  const months = rec.data.monthly.slice(0, 6);
  return (
    <div className="mt-2 flex flex-col items-center">
      <div className="contents">
        <p className="flex flex-col items-center gap-1">
          <span className="flex items-baseline justify-center gap-1.5">
            <span className="num text-[1.2rem] font-semibold leading-none tracking-tight text-ink">
              {n0(k.open)}
            </span>
            <span className="text-caption text-muted">open positions</span>
          </span>
          <span className="flex flex-wrap items-center justify-center gap-x-3 text-caption text-muted">
            <span>{rec.data.month_label}</span>
            <span className="inline-flex items-center gap-1">
              <i
                aria-hidden="true"
                className="inline-block size-2 rounded-sm"
                style={{ backgroundColor: CLOSED }}
              />
              closed
            </span>
            <span className="inline-flex items-center gap-1">
              <i
                aria-hidden="true"
                className="inline-block size-2 rounded-sm"
                style={{ backgroundColor: OPENED }}
              />
              open, due
            </span>
          </span>
        </p>
        <MiniBars points={months} />
      </div>
      <CountryLine<RecruitingView>
        path="/api/talent/recruiting"
        query={{ l2: "SPP" }}
        pick={(d) => n0(d.kpi.open)}
      />
    </div>
  );
}

const LEVEL_SHORT: Record<string, string> = {
  "Accenture Leadership": "Lead",
  "Senior Manager": "SM",
  Manager: "M",
  Consultant: "C",
  Analyst: "An",
  Associate: "As",
};

/** Mini bars: the 12-month attrition of each level group, to the same scale; the figure of every bar is in the accessible name. */
function LevelBars({ rows }: { rows: { label: string; rate: number }[] }) {
  if (rows.length < 1) return null;
  const w = 132;
  const h = 40;
  const gap = 5;
  const n = rows.length;
  const bw = (w - gap * (n - 1)) / n;
  const max = Math.max(...rows.map((r) => r.rate), 0.01);
  return (
    <svg
      viewBox={"0 0 " + w + " " + h}
      className="order-2 mt-2 h-8 w-28 shrink-0"
      role="img"
      aria-label={
        "12-month attrition by level group: " +
        rows.map((r) => `${r.label} ${pct(r.rate).text}`).join("; ")
      }
      preserveAspectRatio="none"
    >
      {rows.map((r, i) => {
        const bh = Math.max(2, (r.rate / max) * (h - 2));
        return (
          <g key={r.label}>
            <title>{`${LEVEL_SHORT[r.label] ?? r.label}: ${pct(r.rate).text}`}</title>
            <rect
              x={i * (bw + gap)}
              y={h - bh}
              width={bw}
              height={bh}
              rx="1.5"
              fill="rgb(var(--rgb-accent))"
              fillOpacity={0.35 + 0.65 * (r.rate / max)}
            />
          </g>
        );
      })}
    </svg>
  );
}

/** Live figure on the Attrition card: the 12-month attrition of Iberia, how much of it is voluntary, and the rate of each level group. */
function AttritionFigure() {
  const at = useApi<AttritionView>("/api/attrition/overview", { org2: "SPP" });
  if (at.error) return null;
  const k = at.data?.kpi;
  if (!k || !at.data)
    return <div className="skeleton mt-3 h-7 w-40" aria-hidden="true" />;
  const rows = at.data.levels
    .filter((l) => l.label !== "Total" && l.total_12m.rate != null)
    .map((l) => ({ label: l.label, rate: l.total_12m.rate as number }));
  return (
    <div className="mt-2 flex flex-col items-center">
      <div className="contents">
        <p className="flex flex-col items-center gap-1">
          <span className="flex items-baseline justify-center gap-1.5">
            <span className="num text-[1.2rem] font-semibold leading-none tracking-tight text-ink">
              {pct(k.total_12m.rate).text}
            </span>
            <span className="text-caption text-muted">
              attrition, 12 months
            </span>
          </span>
          <span className="flex flex-wrap items-center justify-center gap-x-3 text-caption text-muted">
            <span>{n0(k.total_12m.n)} left</span>
            <span>{pct(k.voluntary_12m.rate).text} voluntary</span>
          </span>
        </p>
        <LevelBars rows={rows} />
      </div>
      <CountryLine<AttritionView>
        path="/api/attrition/overview"
        query={{ org2: "SPP" }}
        pick={(d) => pct(d.kpi.total_12m.rate).text}
      />
    </div>
  );
}

/** A hexagon with a vertex up: the six areas and the «more to come» cell tile into a honeycomb. */
const HEX = "polygon(50% 0, 100% 25%, 100% 75%, 50% 100%, 0 75%, 0 25%)";

function Hex({ m, index }: { m: HrModule; index: number }) {
  const live = m.status === "live";
  const body = (
    <>
      <span
        className={
          "rounded-full px-2 py-0.5 text-caption font-medium " +
          (live && m.badge
            ? "bg-[#B45309]/10 text-[#B45309]"
            : live
              ? "bg-positive/10 text-positive"
              : "bg-canvas text-muted ring-1 ring-inset ring-hairline")
        }
      >
        {live ? (m.badge ? "● " + m.badge : "● Live") : "Coming soon"}
      </span>
      <h2 className="mt-1.5 flex items-center gap-2 text-[0.95rem] font-semibold tracking-tight text-ink">
        <span
          className={
            "grid size-7 place-items-center rounded-md " +
            (live
              ? "bg-accent text-on-accent"
              : "bg-canvas text-muted ring-1 ring-inset ring-hairline")
          }
        >
          <ModuleGlyph name={m.icon} className="size-4" />
        </span>
        {m.title}
        {live && (
          <span
            aria-hidden="true"
            className="text-accent transition-transform group-hover:translate-x-1"
          >
            →
          </span>
        )}
      </h2>
      {m.id === "chargeability" ? (
        <ChargeabilityFigure />
      ) : m.id === "hc-plan" ? (
        <HcPlanFigure />
      ) : m.id === "talent-acquisition" ? (
        <TalentFigure />
      ) : m.id === "attrition" ? (
        <AttritionFigure />
      ) : null}
    </>
  );
  return (
    <HexFrame
      index={index}
      live={live}
      href={live ? m.href : undefined}
      label={live ? undefined : m.title + " (coming soon)"}
    >
      {body}
    </HexFrame>
  );
}

/** The hexagon itself: a border layer, a surface layer (both clipped to the same shape) and the content centred inside. */
function HexFrame({
  index,
  live,
  href,
  label,
  children,
}: {
  index: number;
  live: boolean;
  href?: string;
  label?: string;
  children: React.ReactNode;
}) {
  const inner = (
    <>
      <span
        aria-hidden="true"
        style={{ clipPath: HEX }}
        className={
          "absolute inset-0 transition-colors duration-200 " +
          (live ? "bg-border group-hover:bg-accent/60" : "bg-hairline")
        }
      />
      <span
        aria-hidden="true"
        style={{ clipPath: HEX }}
        className={
          "absolute inset-[2px] " + (live ? "bg-surface" : "bg-canvas")
        }
      />
      <span className="absolute inset-0 flex flex-col items-center justify-center px-[2%] text-center scale-[0.86]">
        {children}
      </span>
    </>
  );
  const cls =
    "hub-rise group relative block h-[calc(var(--w)*1.1547)] w-full transition-transform duration-200 " +
    (live
      ? "hover:scale-[1.02] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      : "");
  const style = { animationDelay: String(index * 50) + "ms" };
  return (
    <div
      className="p-[3px]"
      style={{ filter: "drop-shadow(0 2px 3px rgb(0 0 0 / 0.07))" }}
    >
      {href ? (
        <Link href={href} style={style} className={cls}>
          {inner}
        </Link>
      ) : (
        <article style={style} aria-label={label} className={cls}>
          {inner}
        </article>
      )}
    </div>
  );
}

function MoreHex({ index }: { index: number }) {
  return (
    <HexFrame index={index} live={false} label="More areas to come">
      <span
        aria-hidden="true"
        className="grid size-10 place-items-center rounded-full bg-surface text-xl text-muted ring-1 ring-inset ring-hairline"
      >
        +
      </span>
      <p className="mt-2 text-body font-semibold text-ink">
        More areas to come
      </p>
      <p className="mt-0.5 text-caption text-muted">
        Added here as they are built
      </p>
    </HexFrame>
  );
}

/**
 * The honeycomb, in rows of 4, 3, 4, 3... cells: a row of 3 sits between the cells of the rows of 4 above and below it. Today the
 * seven cells make 4-3; if more are needed they go in the next row of 4, then of 3, and so on downwards.
 */
function chunkHive<T>(items: T[]): T[][] {
  const rows: T[][] = [];
  let i = 0;
  for (let r = 0; i < items.length; r++) {
    const size = r % 2 === 0 ? 4 : 3;
    rows.push(items.slice(i, i + size));
    i += size;
  }
  return rows;
}

export function HubPage() {
  const rows = chunkHive<React.ReactNode>([
    ...[...MODULES]
      .sort((x, y) => Number(y.status === "live") - Number(x.status === "live"))
      .map((m, i) => <Hex key={m.id} m={m} index={i} />),
    <MoreHex key="more" index={MODULES.length} />,
  ]);
  return (
    <div className="flex min-h-screen flex-col">
      <header className="mx-auto flex w-full max-w-[1180px] items-center justify-between gap-6 px-4 pb-3 pt-7 md:px-6">
        {/*
          The lockup: the glyph, the name of the portal set to the height of the glyph, and the house signature at its foot,
          smaller than any other text on the page and indented a hair from the name. The indent and the drop in size are what
          say «this is a byline, not a second title»; the signature is whose tool this is, not what the tool is called.
        */}
        <span className="flex items-center gap-3">
          <span
            aria-hidden="true"
            className="grid size-10 shrink-0 place-items-center rounded-lg bg-accent text-on-accent"
          >
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <circle cx="9" cy="8" r="3" />
              <path d="M3 19c0-3.3 2.7-6 6-6s6 2.7 6 6" />
              <circle cx="17" cy="9" r="2.2" />
              <path d="M16 14c2.8 0 5 1.9 5 4.5" />
            </svg>
          </span>
          <span className="flex flex-col">
            <span className="text-[1.75rem] font-semibold leading-none tracking-tight text-ink md:text-[2rem]">
              HR Hub
            </span>
            <span className="ml-[10px] mt-0.5 flex items-center gap-1 text-[0.625rem] leading-none">
              <Wordmark className="text-[0.625rem]" />
              <span aria-hidden="true" className="text-faint">
                ·
              </span>
              <span className="text-muted">Iberia</span>
            </span>
          </span>
        </span>
        <span className="text-caption text-muted">
          {LIVE_COUNT} of {MODULES.length} areas live
        </span>
      </header>

      <main className="mx-auto w-full max-w-[1180px] flex-1 px-4 pb-10 md:px-6">
        <SnapshotNotice />
        <h1 className="mb-5 mt-2 text-[1.625rem] font-semibold leading-tight tracking-tight text-ink md:text-[2rem]">
          Every HR number of Iberia,{" "}
          <span className="text-accent">in one place.</span>
        </h1>
        <section
          aria-label="HR areas"
          className="mx-auto flex max-w-[1180px] flex-col items-center [--w:min(260px,calc(100vw-3rem))] lg:[--w:min(250px,calc((100vw-3rem)/4))]"
        >
          {rows.map((row, r) => (
            <div
              key={r}
              className={
                "contents lg:flex lg:justify-center " +
                (r > 0 ? "lg:-mt-[calc(var(--w)*0.2887)]" : "")
              }
            >
              {row.map((cell, k) => (
                <div key={k} className="w-[var(--w)]">
                  {cell}
                </div>
              ))}
            </div>
          ))}
        </section>
      </main>

      <footer className="border-t border-hairline px-4 py-3 text-caption text-muted md:px-6">
        <p className="mx-auto max-w-[1180px]">
          Local data: it does not leave this machine. Every figure is calculated
          by the engine of its area.{" "}
          <Link
            href="/methodology"
            className="underline underline-offset-2 hover:text-ink"
          >
            Methodology &amp; data quality
          </Link>
        </p>
        <p className="mx-auto mt-1 max-w-[1180px] text-faint">Accenture internal use only.</p>
      </footer>
    </div>
  );
}
