"""A ranking «por X vs plan» is ordered by the AMOUNT of the deviation unless the words ask for a relative one (bank MT-17).

The translator writes both forms as shown measures (abs and %) and picks the order by taste: «Top 3 clientes por Sales vs plan, mejores» came back ordered by
% in v4j (the three best are the clients with a tiny plan: +1.564 %) and by amount in v4i. The deviation the engine defaults to is the amount (`_default_form`),
so the order follows it, unless the question says %, porcentaje, relativo, cumplimiento, proporción, tasa. The amount measure is added to the shown ones when it is
not there. Only a ranking ordered by a deviation against the PLAN in %.
"""

from __future__ import annotations

import re

from app.agents.consulta.v4.ingress.normalize import fold_text
from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Order, Query, Vs

_RELATIVE = re.compile(r"%|\bporcent\w*|\brelativ\w*|\bcumpl\w*|\bproporci\w*|\btasa\b|\bpct\b|\bratio\b|\bgrowth\b|\bcrec\w*")


def abs_order_unless_relative(plan: object, question: str | None, cat: Catalog | None = None) -> object:
    if not isinstance(plan, Query) or _RELATIVE.search(fold_text(question or "")):
        return plan
    cat = cat or load_catalog()
    steps, changed = [], False
    for st in plan.steps:
        by = st.order.by if st.order is not None else None
        if (
            st.output == "ranking"
            and isinstance(by, MeasureSpec)
            and by.vs is not None
            and by.vs.base == "plan"
            and by.vs.form == "pct"
            and st.order.dir in ("asc", "desc")  # type: ignore[union-attr]
            and cat.comparison_target(by.key, "plan", "abs")
        ):
            abs_m = by.model_copy(update={"vs": Vs(base="plan", form="abs")})
            ms = st.measures if abs_m in st.measures else (*st.measures, abs_m)
            if len(ms) <= 6:
                st = st.model_copy(update={"measures": ms, "order": Order(by=abs_m, dir=st.order.dir)})  # type: ignore[union-attr]
                changed = True
        steps.append(st)
    return plan.model_copy(update={"steps": tuple(steps)}) if changed else plan
