"use client";

import { useSearchParams } from "next/navigation";
import { Async } from "@/components/ui/Async";
import { Tabs } from "@/components/ui/Controls";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { HcDelta } from "@/components/ui/HcDelta";
import { PageHeader } from "@/components/ui/PageHeader";
import { changePct, dn0, n0, rate, ratePp, type DimensionRow, type DimensionView } from "@/lib/hcplan";
import { useApi } from "@/lib/use-api";
import { sourceLine } from "./shared";

const VIEWS = [
  { key: "unit", label: "Org Unit L3", first: "Org Unit L3" },
  { key: "level", label: "Level group", first: "Level group" },
  { key: "country", label: "Country", first: "Country" },
] as const;

/** The MU cut by Org Unit L3, level group or country: the plan year against the year before, largest first. */
export function HcExplorePage() {
  const search = useSearchParams();
  const view = VIEWS.find((v) => v.key === search.get("view")) ?? VIEWS[0];
  const data = useApi<DimensionView>("/api/hcplan/dimension", { dim: view.key });
  return (
    <>
      <PageHeader title="Explore" subtitle="The MU (SPP) cut by organisation unit, level group or country, plan year against the year before." />
      <Tabs
        label="Cut"
        items={VIEWS.map((v) => ({ href: v.key === "unit" ? "/hc-plan/explore" : `/hc-plan/explore?view=${v.key}`, label: v.label, active: v.key === view.key }))}
      />
      <Async state={data}>
        {(d) => {
          const { fy_label: fy, prior_label: prior } = d.meta;
          const totalRow: DimensionRow = { label: d.total.label, key: "total", cur: d.total.cur, prior: d.total.prior };
          const columns: Column<DimensionRow>[] = [
            { key: "label", header: view.first, label: view.first, render: (r) => r.label, sort: (r) => r.label },
            { key: "beg", header: `${fy} start`, align: "right", render: (r) => n0(r.cur.beg), sort: (r) => r.cur.beg },
            { key: "end", header: `${fy} end (plan)`, align: "right", render: (r) => n0(r.cur.end), sort: (r) => r.cur.end },
            {
              key: "d",
              header: `vs ${prior} end`,
              align: "right",
              render: (r) => <HcDelta value={r.cur.end - r.prior.end} text={`${dn0(r.cur.end - r.prior.end)} (${changePct(r.cur.end, r.prior.end)})`} />,
              sort: (r) => r.cur.end - r.prior.end,
            },
            { key: "j", header: "Organic joiners", align: "right", render: (r) => n0(r.cur.org_j), sort: (r) => r.cur.org_j },
            {
              key: "va",
              header: <span title="Ventures & Acquisitions: the inorganic joiners of the export">Joiners V&amp;A</span>,
              label: "Joiners from Ventures and Acquisitions",
              align: "right",
              render: (r) => (r.cur.inorg_j ? n0(r.cur.inorg_j) : "—"),
              sort: (r) => r.cur.inorg_j,
            },
            { key: "a", header: "Exits", align: "right", render: (r) => n0(r.cur.tot_a), sort: (r) => r.cur.tot_a },
            { key: "rate", header: `Attrition ${fy}`, align: "right", render: (r) => rate(r.cur.attr_rate), sort: (r) => r.cur.attr_rate },
            { key: "prate", header: `Attrition ${prior}`, align: "right", render: (r) => rate(r.prior.attr_rate) },
            {
              key: "dr",
              header: "Δ rate",
              align: "right",
              render: (r) => <HcDelta value={(r.cur.attr_rate ?? 0) - (r.prior.attr_rate ?? 0)} text={ratePp(r.cur.attr_rate, r.prior.attr_rate)} goodWhen="down" />,
              sort: (r) => (r.cur.attr_rate ?? 0) - (r.prior.attr_rate ?? 0),
            },
            { key: "p", header: "Promotions", align: "right", render: (r) => n0(r.cur.promos), sort: (r) => r.cur.promos },
          ];
          return (
            <>
              <p className="mb-4 text-body text-muted">{sourceLine(d.meta)}</p>
              <DataTable
                caption={`MU (SPP) by ${view.label}`}
                rows={d.rows}
                total={totalRow}
                rowKey={(r) => r.key}
                columns={columns}
                initialSort={view.key === "level" ? undefined : { key: "end", dir: "desc" }} // levels keep their seniority order until a header is clicked
                subRows={(r) => r.children}
                minWidth="min-w-[900px]"
              />
              {view.key !== "unit" ? (
                <p className="mt-2 text-caption text-muted">
                  Open a {view.key === "level" ? "level" : "country"} with ▸ to see it by Org Unit L3. The units the portal does not show (Commercial, Strategy &amp; Consulting) are not listed there; their
                  people are inside the {view.key === "level" ? "level" : "country"} total.
                  {view.key === "level" ? " Levels run from the most senior down; click a header to sort by it." : ""}
                </p>
              ) : null}
              {view.key === "unit" ? (
                <p className="mt-2 text-caption text-muted">
                  Open a unit with ▸ to see it by management level (level group). Organic joiners are the export&apos;s organic joiners; Joiners V&amp;A are its inorganic ones (acquisitions).
                  Units the portal does not show (Commercial, Strategy &amp; Consulting) are not listed; their people are inside the MU total.
                </p>
              ) : null}
            </>
          );
        }}
      </Async>
    </>
  );
}
