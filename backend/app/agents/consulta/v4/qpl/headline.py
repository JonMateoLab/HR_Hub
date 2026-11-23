"""«¿Cómo está X en Y (Z)?» with no metric is the four headline KPIs of the perimeter the translator wrote (golden G06; decision of the controller ISSUE-071/075).

The recogniser (`resolve/recognizers.py::recognize_headline`) takes ONE perimeter. With two or three («Transportation en Mid Market (Accenture Edge)») the question
went to the translator, which wrote Revenue and the answer said «Asumo Revenue»: the perimeter was right and the measures were the translator's guess. Here the
single step it wrote, with only the default measure, gets the headline's. The same object comes back when the question is not that one.
"""

from __future__ import annotations

import re

from app.agents.consulta.v4.ingress.normalize import fold_text as fold
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Query, Vs

_PLAN = Vs(base="plan", form="abs")
_MAX_WORDS = 14
_PUNCT = re.compile(r"[¿?¡!.,;:()]")


def folded_question(question: str | None) -> str:
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", fold(question or ""))).strip()


HEADLINE_MEASURES: tuple[MeasureSpec, ...] = (
    MeasureSpec(key="Revenue"), MeasureSpec(key="Revenue", vs=_PLAN),
    MeasureSpec(key="Sales"), MeasureSpec(key="Sales", vs=_PLAN),
    MeasureSpec(key="Missing Revenues"),
)  # fmt: skip
MARGIN_MEASURES: tuple[MeasureSpec, ...] = (
    MeasureSpec(key="CCI%"),
    MeasureSpec(key="CCI%", vs=Vs(base="plan", form="pp")),
)
# a step holds 6 measures: the margin and its deviation in pp are a second step over the same perimeter


def headline_measures(
    query: Query, question: str | None, *, named_metric: bool, default_measure: str = "Revenue"
) -> Query:
    """«¿Cómo está X en Y?» with no metric named: the single step the translator wrote with only the default measure gets the headline KPIs.
    Only a one-step plain value over any perimeter; a metric, a grouping, a condition or another output is another question."""
    from app.agents.consulta.v4.resolve.recognizers import HEADLINE_CUE

    folded = folded_question(question)
    if named_metric or not HEADLINE_CUE.search(folded) or len(folded.split()) > _MAX_WORDS:
        return query
    if len(query.steps) != 1:
        return query
    st = query.steps[0]
    if (
        st.output != "valor"
        or st.group_by
        or st.condition is not None
        or st.sides is not None
        or not st.measures
    ):
        return query
    if any(m.key != default_measure or m.variant != "estandar" for m in st.measures):
        return query
    first = st.model_copy(update={"measures": HEADLINE_MEASURES})
    second = st.model_copy(update={"id": "s2", "measures": MARGIN_MEASURES})
    return query.model_copy(update={"steps": (first, second), "show": (first.id, "s2")})
