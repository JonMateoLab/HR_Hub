"""H1 figure integrity: an undefined input never becomes 0 in a bridge / decomposition; the Operations variant is
declined (no plan base); Not Assigned is not small accounts; golden mix / rate turns on the real load."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.outputs.base import NotImplementedOutput
from tests.consulta.v4 import oracle as O
from tests.consulta.v4.exec_support import CLIENT, VS, answer, flt, query, step, synthetic_repo
from tests.consulta.v4.execute.test_executor_undefined import Wrap

PLAN_ABS = {"key": "Revenue", "vs": VS("plan", "abs")}
BY_SUBCG = [{"kind": "dim", "name": "Sub-CG"}]
BY_CLIENT = [{"kind": "dim", "name": CLIENT}]


def _none(col):
    def fn(rows):
        for r in rows:
            r[col] = None
        return rows

    return fn


# ---------------------------------------------------------------- D2 (synthetic)
@pytest.mark.parametrize("output", ["puente", "drivers"])
def test_undefined_plan_column_is_declined_not_read_as_zero(output):
    st = step(output=output, measures=[PLAN_ABS], group_by=BY_SUBCG)
    # sanity: the same plan builds on the intact repository
    answer(synthetic_repo(), query(st))
    with pytest.raises(NotImplementedOutput):
        answer(Wrap(_none("Revenue Plan")), query(st))


def test_undefined_gap_is_declined():
    st = step(output="puente", measures=[PLAN_ABS], group_by=BY_SUBCG)
    with pytest.raises(NotImplementedOutput):
        answer(Wrap(_none("Revenue B/(W) Plan")), query(st))


# ---------------------------------------------------------------- Operations variant (synthetic: declined before any math)
@pytest.mark.parametrize("output", ["puente", "drivers"])
def test_operations_variant_is_declined_honestly(output):
    ops = {**PLAN_ABS, "variant": "operations"}
    with pytest.raises(NotImplementedOutput, match="Operations"):
        answer(synthetic_repo(), query(step(output=output, measures=[ops], group_by=BY_SUBCG)))


# ---------------------------------------------------------------- real load
pytestmark_data = pytest.mark.data


@pytest.fixture(scope="module")
def df(real_repo):
    return O.pnl(real_repo.get_fact())


@pytest.mark.data
@pytest.mark.parametrize("output", ["puente", "drivers"])
def test_real_operations_variant_is_declined_not_plugged_into_resto(real_repo, output):
    # Revenue B/(W) Plan Operations = -5.284,67 vs standard -5.372,28 (K-005): 87,61 k$ that the standard plan
    # columns cannot explain. The bridge must refuse, never push them into «resto».
    ops = {**PLAN_ABS, "variant": "operations"}
    with pytest.raises(NotImplementedOutput, match="Operations"):
        answer(real_repo, query(step(output=output, measures=[ops], group_by=BY_CLIENT)))


@pytest.mark.data
def test_real_client_bridge_keeps_not_assigned_apart(real_repo, df):
    od, _ = answer(real_repo, query(step(output="puente", measures=[PLAN_ABS], group_by=BY_CLIENT)))
    pts = od.data["chart"]["series"][0]["points"]
    labels = [p["label"] for p in pts]
    assert "Sin cliente asignado (Not Assigned)" in labels
    assert "Pequeñas cuentas (sin cliente)" not in labels  # Sub-CG 0 is not a client: not on a client axis
    # the Not Assigned step = the pandas sum of Revenue B/(W) Plan of the client «Not Assigned» = -5.545,28
    na = O.total(df, O.isin(df, CLIENT, ["Not Assigned"]), "Revenue B/(W) Plan")
    assert od.data["steps"][labels.index("Sin cliente asignado (Not Assigned)") - 1] == pytest.approx(
        na, abs=0.005
    )
    assert od.data["start"] + sum(od.data["steps"]) == pytest.approx(od.data["end"], abs=0.005)


@pytest.mark.data
def test_real_subcg_bridge_still_names_small_accounts(real_repo):
    od, _ = answer(real_repo, query(step(output="puente", measures=[PLAN_ABS], group_by=BY_SUBCG)))
    labels = [p["label"] for p in od.data["chart"]["series"][0]["points"]]
    assert "Pequeñas cuentas (sin cliente)" in labels and "Sin cliente asignado (Not Assigned)" not in labels


# ---------------------------------------------------------------- C4: golden mix / rate turns, pandas oracle
@pytest.mark.data
def test_golden_drivers_cci_rate_and_mix_by_client_in_mobility(real_repo, df):
    k = {"key": "CCI%", "vs": VS("plan", "pp")}
    od, _ = answer(
        real_repo, query(step(output="drivers", measures=[k], perimeter=flt("Sub-CG", "MOBILITY")))
    )
    m = O.isin(df, "Sub-CG", ["MOBILITY"])
    cols = ["Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"]
    N, Dn, Np, Dp = (O.total(df, m, c) for c in cols)
    g = O.by_group(df[m], CLIENT, cols)
    rate = mix = 0.0
    for v in g.values():
        if v["Revenue"] != 0 and v["Revenue Plan"] != 0:
            w, wp = (
                v["Revenue"] / Dn,
                v["Revenue Plan"] / Dp,
            )  # weights of the client in real and plan revenue
            rate += w * (
                v["Contract CI"] / v["Revenue"] - v["Contract CI Plan"] / v["Revenue Plan"]
            )  # wᵢ(Rᵢ − Rᵖᵢ)
            mix += (w - wp) * v["Contract CI Plan"] / v["Revenue Plan"]  # (wᵢ − wᵖᵢ)Rᵖᵢ
        else:  # enters / leaves the mix: all of its contribution is mix
            mix += v["Contract CI"] / Dn - v["Contract CI Plan"] / Dp
    assert od.data["mix"]["rate"] == pytest.approx(rate, abs=1e-12)  # Σ tasaᵢ
    assert od.data["mix"]["mix"] == pytest.approx(mix, abs=1e-12)  # Σ mezclaᵢ
    assert rate + mix == pytest.approx(N / Dn - Np / Dp, abs=1e-12)  # ΔCCI% = CCI% − CCI%ᵖ, exactly


@pytest.mark.data
def test_golden_contribucion_cci_rate_and_mix_by_sub_cg(real_repo, df):
    from app.agents.consulta.v4.outputs.contribucion import contributions

    k = {"key": "CCI%", "vs": VS("plan", "pp")}
    from tests.consulta.v4.exec_support import run

    ep, res = run(real_repo, query(step(output="contribucion", measures=[k], group_by=BY_SUBCG)))
    sr = res.result("s1")
    m = next(x for x in sr.compiled.measures if x.id == sr.compiled.shown[0])
    kk = contributions(sr, m, list(sr.universe))
    cols = ["Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"]
    allm = O.isin(df, "Sub-CG", list({r.key[0] for r in sr.universe if r.key[0]}))
    Dn, Dp = O.total(df, allm, "Revenue"), O.total(df, allm, "Revenue Plan")
    g = {k_.casefold(): v for k_, v in O.by_group(df, "Sub-CG", cols).items()}
    checked = 0
    for r, c, ta, mz in zip(kk.rows, kk.c, kk.tasa, kk.mezcla, strict=True):
        v = g.get((r.key[0] or "").casefold())
        if v is None or v["Revenue"] == 0 or v["Revenue Plan"] == 0:
            continue
        # cᵢ = Nᵢ/D − Nᵖᵢ/Dᵖ ; tasaᵢ = wᵢ(Rᵢ − Rᵖᵢ) ; mezclaᵢ = (wᵢ − wᵖᵢ)Rᵖᵢ ; tasa + mezcla = c
        assert c == pytest.approx(v["Contract CI"] / Dn - v["Contract CI Plan"] / Dp, abs=1e-12)
        w, wp = v["Revenue"] / Dn, v["Revenue Plan"] / Dp
        assert ta == pytest.approx(
            w * (v["Contract CI"] / v["Revenue"] - v["Contract CI Plan"] / v["Revenue Plan"]), abs=1e-12
        )
        assert mz == pytest.approx((w - wp) * v["Contract CI Plan"] / v["Revenue Plan"], abs=1e-12)
        checked += 1
    assert checked >= 3 and sum(kk.c) == pytest.approx(kk.total, abs=1e-12)
