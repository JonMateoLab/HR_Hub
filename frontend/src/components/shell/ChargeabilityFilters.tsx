"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ASK_NOTE, FilterPanel } from "@/components/shell/FilterPanel";
import { FilterSelect } from "@/components/ui/FilterSelect";
import { useCut } from "@/lib/cut";
import { useFilters, type FilterKey } from "@/lib/filters";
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
  const { values, any, set, clear } = useFilters();
  // el career level se ofrece DENTRO del grupo elegido: con «Manager» puesto, el unico CL que queda es el 7
  const state = useApi<Options>("/api/cargable/filter-options", { as_of: cut.asOf, l3: values.l3, l4: values.l4, l5: values.l5, level: values.level });
  // la ultima lista se queda mientras carga la siguiente, para que un select no se vacie bajo la mano
  const [kept, setKept] = useState<Options>(NO_OPTIONS);
  useEffect(() => {
    if (state.data) setKept(state.data);
  }, [state.data]);
  const off = INACTIVE.some((p) => pathname.startsWith(p));
  // cambiar un filtro suelta lo que solo existia dentro de el: lo decide `clearedBy`, no esta llamada
  const change = (key: FilterKey, v: string | null) => set({ [key]: v });
  return (
    <FilterPanel onClear={any && !off ? clear : null} note={off ? ASK_NOTE : null}>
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
    </FilterPanel>
  );
}
