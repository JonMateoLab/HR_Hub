"""True-but-odd values on synthetic facts (unit lane): they pass, with an annotation when they are a headline outlier.
v2 rejected these with fixed bounds (Grifols B2B 22x, Adecco 20 k$, GILC pp beyond ±100). The real-load version is
test_odd_but_true_data.py."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.verify import verify
from app.agents.consulta.v4.verify._contract import Range
from tests.consulta.v4.verify._fakes import FOOTER, Env, Fact, Row, StepRes, query, step

CLIENT = "Master Client Level 1 Name"


class _R:
    def __init__(self, rg):
        self.rg = rg

    def range_of(self, measure, level):
        return self.rg


def _entity(measure, value, unit, display, label="X"):
    f = Fact("f1", label, measure, value, unit, display)
    plan = query(step(measures=[{"key": measure}], perimeter={"op": "set", "name": "top_client"}))
    from app.agents.consulta.v4.qpl import ValidationContext

    return Env(
        plan=plan, facts=(f,), ctx=ValidationContext(level="bound", provenance=frozenset({"set:top_client"})),
        answer_md=f"**{label}**: **{display}**.\n\n{FOOTER}",
    )  # fmt: skip


@pytest.mark.parametrize(
    ("measure", "value", "unit", "display"),
    [
        ("B2B", 2221.14, "%", "2.221,14 %"),  # Grifols
        ("Revenue", 20.0, "k$", "20,00 k$"),  # a 20 k$ client (Adecco)
        ("CCI% B/(W) LFY", -161.0, "pp", "−161,00 pp"),  # IAG
        ("CCI%", -17.29, "%", "−17,29 %"),  # Ferrovial
        ("CCI%", -10.79, "%", "−10,79 %"),  # Gestamp
    ],
)
def test_entity_lookups_of_odd_values_are_verified(measure, value, unit, display):
    v = verify(_entity(measure, value, unit, display).input())
    assert v.outcome == "verified" and v.show_figures and not v.failures


def test_a_headline_outlier_in_a_ranking_is_verified_and_annotated():
    f = Fact("f1", "GRIFOLS S.A.", "B2B", 2221.14, "%", "2.221,14 %")
    plan = query(
        step(output="ranking", measures=[{"key": "B2B"}], group_by=[{"kind": "dim", "name": CLIENT}])
    )
    sr = StepRes(
        output="ranking",
        facts=(f,),
        rows=(Row("GRIFOLS S.A.", {"B2B": 22.2114}),),
        rows_total=300,
        order_key="B2B",
        order_dir="desc",
    )
    e = Env(
        plan=plan,
        facts=(f,),
        steps=(sr,),
        answer_md=f"**GRIFOLS S.A.** lidera con **2.221,14 %**.\n\n{FOOTER}",
        ranges=_R(Range(-45.0, 1160.0, -20.0, 700.0, 300)),
    )
    v = verify(e.input())
    assert v.outcome == "verified" and v.checks["VC-11"] == "annotated" and v.caveats_to_add
