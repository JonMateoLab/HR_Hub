"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useCut } from "@/lib/cut";
import { clearedBy, NO_FILTERS, useFilters, type FilterKey } from "@/lib/filters";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useApi } from "@/lib/use-api";

interface Options {
  countries: string[];
  l3: string[];
  l4: string[];
  l5: string[];
  l6: string[];
  levels: string[];
  mgmt_levels: string[];
}
const NO_OPTIONS: Options = { countries: [], l3: [], l4: [], l5: [], l6: [], levels: [], mgmt_levels: [] };

/** Sheets whose figures are not cut by country, Org Unit or level: the filters stay on screen (and in the links) but are inactive. */
const INACTIVE = ["/chargeability/ask"];

/**
 * The filters of Chargeability, in the left column of every sheet: country, Org Unit L3 > L4 > L5 > L6 and Management Level Group.
 * They live in the URL, so each sheet reads the same selection and every link keeps it. Options follow what is chosen above them.
 */
export function ChargeabilityFilters() {
  const cut = useCut();
  const pathname = usePathname();
  const { values, any } = useFilters();
  // el career level se ofrece DENTRO del grupo elegido: con «Manager» puesto, el unico CL que queda es el 7
  const state = useApi<Options>("/api/cargable/filter-options", { as_of: cut.asOf, l3: values.l3, l4: values.l4, l5: values.l5, level: values.level });
  // keep the last list while a new one loads, so a select never blanks under the user's hand
  const [kept, setKept] = useState<Options>(NO_OPTIONS);
  useEffect(() => {
    if (state.data) setKept(state.data);
  }, [state.data]);
  const inactive = INACTIVE.some((p) => pathname.startsWith(p));
  const change = (key: FilterKey, v: string | null) =>
    cut.update({ [key]: v, ...Object.fromEntries(clearedBy(key).map((k) => [k, null])) });
  const off = inactive;
  return (
    <div role="group" aria-label="Filters" className="grid grid-cols-2 gap-3 lg:grid-cols-1">
      <p className="eyebrow col-span-full">Filters</p>
      <FilterSelect label="Country" allLabel="All countries" value={values.country} options={kept.countries} off={off} onChange={(v) => change("country", v)} />
      <FilterSelect label="Org Unit L3" allLabel="All services" value={values.l3} options={kept.l3} off={off} onChange={(v) => change("l3", v)} />
      <FilterSelect label="Org Unit L4" allLabel="All Org Unit L4" value={values.l4} options={kept.l4} off={off} onChange={(v) => change("l4", v)} />
      {values.l4 ? <FilterSelect label="Org Unit L5" allLabel="All Org Unit L5" value={values.l5} options={kept.l5} off={off} emptyIsNone onChange={(v) => change("l5", v)} /> : null}
      {values.l5 ? <FilterSelect label="Org Unit L6" allLabel="All Org Unit L6" value={values.l6} options={kept.l6} off={off} emptyIsNone onChange={(v) => change("l6", v)} /> : null}
      <FilterSelect label="Management Level Group" allLabel="All Management Level Groups" value={values.level} options={kept.levels} off={off} onChange={(v) => change("level", v)} />
      <FilterSelect
        label="Management Level"
        allLabel={values.level ? `All of ${values.level}` : "All Management Levels"}
        value={values.mgmt_level}
        options={kept.mgmt_levels}
        off={off}
        onChange={(v) => change("mgmt_level", v)}
      />
      {any && !off ? (
        <button
          type="button"
          onClick={() => cut.update({ ...NO_FILTERS })}
          className="col-span-full inline-flex h-9 items-center justify-center rounded-md border border-border bg-surface px-3 text-body font-medium text-ink hover:bg-sunken"
        >
          Clear filters
        </button>
      ) : null}
      {off ? (
        <p role="note" className="col-span-full text-caption text-muted">
          Ask answers each question on its own, so these filters do not apply here. They are kept for the other sheets.
        </p>
      ) : null}
    </div>
  );
}
