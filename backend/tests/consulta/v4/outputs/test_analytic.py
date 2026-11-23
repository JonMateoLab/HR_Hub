"""P3 analytic outputs on the synthetic Book1: drivers identities, contribution as a % of the base, default axis of
the analytic outputs and the total of a measure axis."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.compile import compile_query
from app.agents.consulta.v4.qpl import load_catalog, parse_turn_plan
from tests.consulta.v4.exec_support import CLIENT, VS, answer, flt, query, step, synthetic_repo

REPO = synthetic_repo()
REV_PLAN = {"key": "Revenue", "vs": VS("plan", "abs")}
REV_PCT = {"key": "Revenue", "vs": VS("plan", "pct")}
CCI_PP = {"key": "CCI%", "vs": VS("plan", "pp")}


def axis_of(output, perimeter=None, measure=REV_PLAN):
    kw = {} if perimeter is None else {"perimeter": perimeter}
    ep = compile_query(parse_turn_plan(query(step(output=output, measures=[measure], **kw))), load_catalog())
    return ep.steps[0].request_dims


@pytest.mark.parametrize("output", ["puente", "drivers", "contribucion"])
def test_default_axis(output):
    assert axis_of(output) == ("Sub-CG",)
    assert axis_of(output, flt("Sub-CG", "LS")) == (CLIENT,)
    assert axis_of(output, flt("Cluster", "Transportation")) == (CLIENT,)
    assert axis_of(output, flt(CLIENT, "AIRBUS GROUP")) == ("Service Group",)
    assert axis_of(output, flt("Country/ Location", "Spain")) == ("Sub-CG",)


def test_drivers_identities_hold_on_the_synthetic_book():
    for m in (REV_PLAN, REV_PCT, CCI_PP):
        od, _ = answer(REPO, query(step(output="drivers", measures=[m])))
        d = od.data
        assert sum(c["c"] for c in d["contributions"]) == pytest.approx(d["delta"], abs=1e-9)
        assert d["ci"]["volume"] + d["ci"]["rate"] == pytest.approx(d["ci"]["gap"], abs=1e-9)
        assert d["mix"]["rate"] + d["mix"]["mix"] == pytest.approx(d["mix"]["delta"], abs=1e-12)
        scale = 100.0 if d["unit"] == "pp" else 1.0
        assert sum(d["parts_display"]) == pytest.approx(round(d["delta"] * scale, 2), abs=1e-9)
        assert od.headline.template == "drivers.headline"


def test_drivers_last_year_base_is_an_explicit_gap():
    from app.agents.consulta.v4.outputs import NotImplementedOutput

    with pytest.raises(NotImplementedOutput):
        answer(REPO, query(step(output="drivers", measures=[{"key": "Revenue", "vs": VS("lfy", "abs")}])))


def test_contribution_pct_of_plan_sums_to_the_pct():
    od, res = answer(
        REPO,
        query(step(output="contribucion", measures=[REV_PCT], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
    )
    assert sum(c["c"] for c in od.data["contributions"]) == pytest.approx(od.data["delta"], abs=1e-12)
    assert od.data["delta"] == pytest.approx(res.result("s1").total["Revenue@plan:pct"].value, abs=1e-12)


def test_measure_axis_total_is_the_sum_of_its_members():
    ax = [{"kind": "measure_axis", "name": "backlog_horizonte"}]
    od, res = answer(
        REPO, query(step(output="composicion", measures=[{"key": "Current FY Backlog"}], group_by=ax))
    )
    rows = [r.cells["Current FY Backlog"].value for r in res.result("s1").universe]
    assert res.result("s1").total["Current FY Backlog"].value == pytest.approx(sum(rows), abs=1e-9)
    assert sum(od.data["rows"]) + od.data["rest"] == pytest.approx(od.data["total"], abs=0.005)


def test_composicion_shares_need_a_positive_total_and_one_sign():
    od, _ = answer(
        REPO,
        query(
            step(
                output="composicion",
                measures=[{"key": "Revenue"}],
                group_by=[{"kind": "dim", "name": "Sub-CG"}],
            )
        ),
    )
    assert od.visual.shares is True and all(b.template != "composicion.mixed" for b in od.body)
