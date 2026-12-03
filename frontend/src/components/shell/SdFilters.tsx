"use client";

import { usePathname } from "next/navigation";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useSdFilters, type SdMeta, type SdOptions } from "@/lib/supply";
import { useApi } from "@/lib/use-api";

/** Ask answers each question on its own, so the filters stay on screen (and in the links) but are inactive there. */
const ASK_NOTE = "Ask answers each question on its own, so these filters do not apply here. They are kept for the other sheets.";

/** The filters of Supply & Demand, in the left column of every sheet: month (one file each), Org Unit L3, country and level group. */
export function SdFilters() {
  const { values, anyCut, set } = useSdFilters();
  const pathname = usePathname();
  const meta = useApi<SdMeta>("/api/supply/meta");
  const opts = useApi<SdOptions>("/api/supply/options", { month: values.month });
  const off = pathname.startsWith("/supply-demand/ask");
  const months = meta.data?.months ?? [];
  const latest = meta.data?.latest ?? null;
  const labels = Object.fromEntries(months.map((m) => [m.key, m.label]));
  return (
    <div role="group" aria-label="Filters" className="grid grid-cols-2 gap-3 lg:grid-cols-1">
      <p className="eyebrow col-span-full">Filters</p>
      <FilterSelect
        label="Month"
        allLabel={latest ? `Latest (${labels[latest] ?? latest})` : "Latest"}
        value={values.month && values.month !== latest ? values.month : null}
        options={[...months].reverse().map((m) => m.key)}
        labels={labels}
        off={off}
        onChange={(v) => set({ month: v })}
      />
      <FilterSelect label="Org Unit L3" allLabel="SPP (all units)" value={values.unit} options={opts.data?.units ?? []} off={off} onChange={(v) => set({ unit: v })} />
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={opts.data?.countries ?? []} off={off} onChange={(v) => set({ country: v })} />
      <FilterSelect label="Management Level Group" allLabel="All level groups" value={values.level} options={opts.data?.levels ?? []} off={off} onChange={(v) => set({ level: v })} />
      {(anyCut || (values.month && values.month !== latest)) && !off ? (
        <button
          type="button"
          onClick={() => set({ month: null, unit: null, country: null, level: null })}
          className="col-span-full inline-flex h-9 items-center justify-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken"
        >
          Clear filters
        </button>
      ) : null}
      {off ? (
        <p role="note" className="col-span-full text-caption text-muted">
          {ASK_NOTE}
        </p>
      ) : null}
    </div>
  );
}
