"use client";

import { usePathname } from "next/navigation";
import { ASK_NOTE, FilterPanel } from "@/components/shell/FilterPanel";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useSdFilters, type SdMeta, type SdOptions } from "@/lib/supply";
import { useApi } from "@/lib/use-api";

/** The filters of Supply & Demand, in the left column of every sheet: month (one file each), Org Unit L3, country and level group. */
export function SdFilters() {
  const { values, any, set, clear } = useSdFilters();
  const pathname = usePathname();
  const meta = useApi<SdMeta>("/api/supply/meta");
  const opts = useApi<SdOptions>("/api/supply/options", { month: values.month });
  const off = pathname.startsWith("/supply-demand/ask");
  const months = meta.data?.months ?? [];
  const latest = meta.data?.latest ?? null;
  const labels = Object.fromEntries(months.map((m) => [m.key, m.label]));
  // el mes no es un recorte: es que fichero se mira, pero el boton de limpiar tambien lo devuelve al ultimo
  const otherMonth = !!values.month && values.month !== latest;
  return (
    <FilterPanel onClear={(any || otherMonth) && !off ? clear : null} note={off ? ASK_NOTE : null}>
      <FilterSelect
        label="Month"
        allLabel={latest ? `Latest (${labels[latest] ?? latest})` : "Latest"}
        value={otherMonth ? values.month : null}
        options={[...months].reverse().map((m) => m.key)}
        labels={labels}
        off={off}
        onChange={(v) => set({ month: v })}
      />
      <FilterSelect label="Org Unit L3" allLabel="SPP (all units)" value={values.unit} options={opts.data?.units ?? []} off={off} onChange={(v) => set({ unit: v })} />
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={opts.data?.countries ?? []} off={off} onChange={(v) => set({ country: v })} />
      <FilterSelect label="Management Level Group" allLabel="All level groups" value={values.level} options={opts.data?.levels ?? []} off={off} onChange={(v) => set({ level: v })} />
    </FilterPanel>
  );
}
