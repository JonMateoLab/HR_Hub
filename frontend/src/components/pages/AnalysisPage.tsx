"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Async } from "@/components/ui/Async";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Delta, GoalBadge } from "@/components/ui/Delta";
import { KpiTile } from "@/components/ui/KpiTile";
import { PageHeader, Section } from "@/components/ui/PageHeader";
import { PeriodNote } from "@/components/ui/PeriodNote";
import { useCut } from "@/lib/cut";
import { useFilters } from "@/lib/filters";
import { CATEGORY_LABEL, fte, hours, longDate, pct, pp, PERIOD_LABEL, shortDate, signed } from "@/lib/format";
import type { AnalysisNode, AnalysisView } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const tag = "rounded-sm border border-border px-1.5 py-px text-[0.6875rem] font-normal text-muted";

/**
 * Analysis: what a single photo does not say. It reads EVERY published cut for the selection of the filters (so it follows the period
 * and the filters, not the cut chosen above): whom to review first, whether each node is chronic or recent, whether the move of the
 * total is rate or mix, and what a healthy aggregate hides. Every node links to Focus on that node.
 */
export function AnalysisPage() {
  const cut = useCut();
  const { values } = useFilters();
  const state = useApi<AnalysisView>("/api/cargable/analysis", { period: cut.period, ...values });
  return (
    <Async state={state}>
      {(d) => {
        const first = d.cuts[0];
        const last = d.cuts[d.cuts.length - 1];
        /** Focus on a node: its path becomes the Org Unit filters (the selection of the left column stays). */
        const nodeHref = (path: string[]) => {
          const extra: Record<string, string | null> = { by: null };
          if (path[0]) extra[d.kind.first] = path[0];
          if (d.kind.second && path[1]) extra[d.kind.second] = path[1];
          return cut.href("/chargeability/focus", extra);
        };
        const node = (r: AnalysisNode, tags = true): ReactNode => (
          <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
            <Link href={nodeHref(r.path)} title="Open this node in Focus" className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
              {r.label}
            </Link>
            {tags && r.chronic ? <span className={tag}>chronic</span> : null}
            {tags && r.trend === "improves" ? <span className="text-caption text-positive">improves</span> : null}
            {tags && r.trend === "worsens" ? <span className={`${tag} text-negative`}>worsens</span> : null}
          </span>
        );
        const reference = d.reference;
        const madeOf = (r: AnalysisNode): ReactNode =>
          r.made_of ? (
            <span className="block max-w-[34ch] text-caption text-muted">
              has excess <strong className="font-medium text-ink">{r.made_of.key}</strong> ({signed(r.made_of.excess_pp, 1).text} pp vs {reference})
              <span className="block">
                — {CATEGORY_LABEL[r.made_of.key] ?? r.made_of.key} · {fte(r.made_of.unassigned_fte).text} FTE unassigned
              </span>
            </span>
          ) : (
            <span className="text-caption text-muted">nothing in excess vs {reference}</span>
          );

        const reviewColumns: Column<AnalysisNode>[] = [
          { key: "node", header: "Node", label: "Node", render: (r) => node(r), sort: (r) => r.label },
          {
            key: "sustained",
            header: "Sustained hours",
            label: "Deficit hours sustained over the cuts",
            align: "right",
            render: (r) => <span className="font-semibold text-negative">{hours(r.sustained_h).text}</span>,
            sort: (r) => r.sustained_h,
          },
          { key: "deficit", header: "Deficit", align: "right", render: (r) => hours(r.deficit_h).text, sort: (r) => r.deficit_h },
          { key: "cuts", header: "Cuts", label: "Cuts below the target", align: "right", render: (r) => `${r.cuts_below}/${r.cuts_present}`, sort: (r) => r.cuts_below },
          { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.fte).text, sort: (r) => r.fte },
          { key: "chg", header: "Chargeability", align: "right", render: (r) => pct(r.chg).text, sort: (r) => r.chg },
          {
            key: "goal",
            header: "Target",
            align: "right",
            render: (r) => (
              <span className="inline-flex items-center justify-end gap-2">
                {pct(r.goal).text}
                <GoalBadge source={r.goal_source} />
              </span>
            ),
          },
          { key: "var", header: "vs target", align: "right", render: (r) => <Delta value={r.var_pp_exact} />, sort: (r) => r.var_pp_exact },
          { key: "made", header: "What it is made of", render: madeOf },
        ];

        const gapColumns: Column<AnalysisNode>[] = d.cuts.map((c, i) => ({
          key: `gap${i}`,
          header: shortDate(c),
          label: `Gap against the target at the cut of ${longDate(c)}`,
          align: "right",
          render: (r) => {
            const g = r.gaps[i];
            return g === null || g === undefined ? <span className="text-muted">—</span> : <span className={g < d.thresholds.below_pp ? "text-negative" : g > 1 ? "text-positive" : ""}>{signed(g, 1).text}</span>;
          },
          sort: (r) => r.gaps[i] ?? null,
        }));
        const persistenceColumns: Column<AnalysisNode>[] = [
          { key: "node", header: "Node", label: "Node", render: (r) => node(r, false), sort: (r) => r.label },
          { key: "state", header: "State", render: (r) => <StateTags r={r} />, sort: (r) => (r.chronic ? 2 : r.cuts_below > 0 ? 1 : 0) },
          { key: "cuts", header: "Cuts", label: "Cuts below the target", align: "right", render: (r) => `${r.cuts_below}/${r.cuts_present}`, sort: (r) => r.cuts_below },
          ...gapColumns,
          { key: "worst", header: "Worst", align: "right", render: (r) => <Delta value={r.worst} />, sort: (r) => r.worst },
          {
            key: "trend",
            header: "Trend",
            label: "Trend: the last two cuts against the first two",
            render: (r) =>
              r.trend === null || r.trend_pp === null ? (
                "—"
              ) : (
                <span className={r.trend === "improves" ? "text-positive" : r.trend === "worsens" ? "text-negative" : "text-muted"}>
                  {r.trend} <span className="num">{signed(r.trend_pp, 1).text} pp</span>
                </span>
              ),
            sort: (r) => r.trend_pp,
          },
          {
            key: "noise",
            header: "Its noise",
            align: "right",
            render: (r) => (r.noise_pp === null ? "—" : <span title={r.last_jump_unusual ? "The last jump is exceptional for this node" : undefined}>±{signed(r.noise_pp, 1).text.replace(/^\+/, "")} pp{r.last_jump_unusual ? " !" : ""}</span>),
            sort: (r) => r.noise_pp,
          },
          { key: "deficit", header: "Deficit", align: "right", render: (r) => hours(r.deficit_h).text, sort: (r) => r.deficit_h },
          { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.fte).text, sort: (r) => r.fte },
        ];

        const m = d.mix;
        return (
          <>
            <PageHeader
              title={`${d.label} analysis`}
              subtitle={`${PERIOD_LABEL[d.period]}. What a single photo does not say: whether the problem is chronic, whether the improvement is real or a matter of composition, what a healthy aggregate hides, and whom to review first.`}
            />
            <PeriodNote basis={d.period_basis} />
            <p className="mb-2 max-w-[90ch] text-caption text-muted">
              Reading <strong className="font-medium text-ink">{d.label === "Iberia" ? "all Iberia" : d.label}</strong> over the <strong className="font-medium text-ink">{d.cuts.length} published cuts</strong> ({first ? longDate(first) : "—"} → {last ? longDate(last) : "—"}),
              so it follows the period and the filters, not the cut chosen above. Every figure comes from the same engine as the rest of the portal; each node links to Focus, where you can check where each number comes from.
            </p>

            <Section title="Whom do I review first" flush>
              <p className="mb-4 max-w-[90ch] text-body text-muted">
                One list, with its criterion written: <strong className="font-medium text-ink">deficit hours sustained</strong> (deficit × cuts below ÷ cuts). They are the hours that are missing, discounted when the problem
                is a single cut. The raw deficit sits next to it so you can disagree with the order, and every row says what its non-chargeable time is made of.
              </p>
              {d.review.rows.length === 0 ? (
                <Empty>No node of this selection is below its target.</Empty>
              ) : (
                <>
                  <p className="mb-2 text-caption text-muted">
                    Top {d.review.rows.length} nodes by sustained deficit hours · {d.review.n_below} of {d.review.n_nodes} nodes are below the target
                  </p>
                  <DataTable caption="Nodes by sustained deficit hours" rows={d.review.rows} rowKey={(r) => r.label} initialSort={{ key: "sustained", dir: "asc" }} columns={reviewColumns} minWidth="min-w-[980px]" />
                </>
              )}
            </Section>

            <Section title="Is it a constant or is it today">
              <p className="mb-4 max-w-[90ch] text-body text-muted">
                The gap of every node in the {d.cuts.length} published cuts. A node that has been down for five cuts and one that has just fallen call for different conversations, and in a single photo they look alike.{" "}
                <strong className="font-medium text-ink">{d.persistence.counts.chronic}</strong> have been below in every cut where they appear, <strong className="font-medium text-ink">{d.persistence.counts.improves}</strong> improve and{" "}
                <strong className="font-medium text-ink">{d.persistence.counts.worsens}</strong> get worse. «Below» is a gap worse than {signed(d.thresholds.below_pp, 1).text} pp; nodes of fewer than {d.thresholds.min_fte} FTE are left out, where a couple of absences move several points.
              </p>
              {d.persistence.rows.length === 0 ? (
                <Empty>There are no nodes below this selection to follow.</Empty>
              ) : (
                <>
                  <p className="mb-2 text-caption text-muted">Gap against the target in each cut · {d.persistence.rows.length} nodes</p>
                  <DataTable caption="Gap against the target in each cut" rows={d.persistence.rows} rowKey={(r) => r.label} columns={persistenceColumns} minWidth="min-w-[1100px]" />
                  <p className="mt-2 max-w-[90ch] text-caption text-muted">
                    «Its noise» is how much that node moves from one cut to the next (standard deviation of the jumps of its chargeability): a « !» marks the last jump as exceptional for it. It changes no threshold (the alert
                    thresholds stay provisional) but avoids treating alike a unit that swings ±8 pp every fortnight and one that never moves. The trend is the last two cuts against the first two; a move of {d.thresholds.trend_pp} pp or
                    more counts as improving or worsening.
                  </p>
                </>
              )}
            </Section>

            <Section title="Have we improved, or has the composition changed">
              {m === null ? (
                <Empty>At least two cuts with this selection are needed to split its move.</Empty>
              ) : (
                <>
                  <p className="mb-4 max-w-[90ch] text-body text-muted">
                    From the cut of {longDate(m.from)} to the cut of {longDate(m.to)}, {d.label === "Iberia" ? "Iberia" : d.label} goes from {pct(m.chg_from).text} to {pct(m.chg_to).text}. That move splits in two: what each unit has improved
                    or worsened (rate) and how the weight has moved between units (mix). They are different conversations and the aggregate figure does not tell them apart.
                  </p>
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <KpiTile label="Total change" value={<Delta value={m.total_pp} />} sub={`${shortDate(m.from)} → ${shortDate(m.to)}`} />
                    <KpiTile label="By rate" value={<Delta value={m.rate_pp} />} sub="each unit, at today's weight" />
                    <KpiTile label="By mix" value={<Delta value={m.mix_pp} />} sub="the weight moves between units" />
                    <KpiTile label="Assigned to no one" value={<Delta value={m.unassigned_pp} />} sub="units that enter or leave, and those not shown" />
                  </div>
                  <p className="mt-3 text-body font-medium text-ink">{m.dominant === "rate" ? "What drives this fortnight is the rate." : "What drives this fortnight is the mix."}</p>
                  <p className="mb-2 mt-4 text-caption text-muted">Contribution of each unit to the change of {d.label === "Iberia" ? "Iberia" : d.label}</p>
                  <DataTable
                    caption="Contribution of each unit to the change"
                    rows={m.rows}
                    rowKey={(r) => r.label}
                    initialSort={{ key: "contribution", dir: "asc" }}
                    minWidth="min-w-[860px]"
                    columns={[
                      { key: "unit", header: "Unit", render: (r) => r.label, sort: (r) => r.label },
                      { key: "contribution", header: "Contributes", align: "right", render: (r) => <Delta value={r.contribution_pp} />, sort: (r) => r.contribution_pp },
                      { key: "rate", header: "By rate", align: "right", render: (r) => <Delta value={r.rate_pp} />, sort: (r) => r.rate_pp },
                      { key: "mix", header: "By mix", align: "right", render: (r) => <Delta value={r.mix_pp} />, sort: (r) => r.mix_pp },
                      { key: "chg", header: "Its chargeability", align: "right", render: (r) => `${pct(r.chg_from).text} → ${pct(r.chg_to).text}` },
                      { key: "weight", header: "Its weight", align: "right", render: (r) => `${pct(r.weight_from).text} → ${pct(r.weight_to).text}` },
                      { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.fte).text, sort: (r) => r.fte },
                    ]}
                  />
                  <p className="mt-2 max-w-[90ch] text-caption text-muted">
                    The three terms add up exactly to the total change, which is taken from the real total and not from the sum of the parts: what does not add up is declared in «assigned to no one» instead of being spread out of sight.
                    A unit can improve its own chargeability and still subtract if it loses weight.
                  </p>
                </>
              )}
            </Section>

            <Section title="What a healthy aggregate hides">
              <p className="mb-4 max-w-[90ch] text-body text-muted">
                The gross deficit each service has inside: only its units below target, without netting the ones above. The aggregate publishes the net, which is the right figure to know how the service is doing and the worst
                possible one to know how many teams to go and see.
              </p>
              {d.hidden.rows.length === 0 ? (
                <Empty>There is no service with units below it in this selection.</Empty>
              ) : (
                <DataTable
                  caption="Services ordered by the deficit they hide"
                  rows={d.hidden.rows}
                  rowKey={(r) => r.label}
                  initialSort={{ key: "internal", dir: "asc" }}
                  minWidth="min-w-[860px]"
                  columns={[
                    {
                      key: "service",
                      header: "Service",
                      render: (r) => (
                        <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
                          <Link href={nodeHref([r.label])} title="Open this node in Focus" className="underline decoration-hairline underline-offset-4 hover:decoration-ink">
                            {r.label}
                          </Link>
                          {r.looks_healthy ? <span className={tag}>looks healthy</span> : null}
                        </span>
                      ),
                      sort: (r) => r.label,
                    },
                    { key: "aggregate", header: "Aggregate", align: "right", render: (r) => <Delta value={r.aggregate_gap_pp} />, sort: (r) => r.aggregate_gap_pp },
                    { key: "internal", header: "Internal deficit", align: "right", render: (r) => <span className="font-semibold text-negative">{hours(r.internal_deficit_h).text}</span>, sort: (r) => r.internal_deficit_h },
                    { key: "units", header: "Units", label: "Units below the target", align: "right", render: (r) => `${r.units_below}/${r.units}`, sort: (r) => r.units_below },
                    {
                      key: "worst",
                      header: "Worst unit",
                      render: (r) =>
                        r.worst ? (
                          <span>
                            {r.worst.label}
                            <span className="block text-caption text-muted">
                              {pp(r.worst.gap_pp).text} · {hours(r.worst.deficit_h).text} · {fte(r.worst.fte).text} FTE
                            </span>
                          </span>
                        ) : (
                          "—"
                        ),
                    },
                    { key: "fte", header: "FTE", align: "right", render: (r) => fte(r.fte).text, sort: (r) => r.fte },
                  ]}
                />
              )}
            </Section>
          </>
        );
      }}
    </Async>
  );
}

function StateTags({ r }: { r: AnalysisNode }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {r.chronic ? <span className={tag}>chronic</span> : <span className="text-caption text-muted">{r.cuts_below === 0 ? "—" : "recent"}</span>}
    </span>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-2xl border border-dashed border-border bg-surface px-6 py-5 text-body text-muted">{children}</p>;
}
