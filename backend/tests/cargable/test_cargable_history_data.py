"""History on the real cuts (needs at least two cuts in the sources folder). Skips with an explicit reason otherwise."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable import views
from app.cargable.api import create_app
from tests.cargable.conftest import stored

pytestmark = pytest.mark.data


def test_every_cut_is_clean(real_cuts):
    for load in real_cuts:
        assert load.dq["summary"]["fail"] == 0, (load.manifest["as_of"], [c for c in load.dq["checks"] if c["status"] == "fail"])
        ids = {c["id"]: c["status"] for c in load.dq["checks"]}
        assert ids["leaf-sum-equals-root:PTD"] == ids["leaf-sum-equals-root:QTD"] == "ok"
    dates = [load.manifest["as_of"][0] for load in real_cuts]
    assert dates == sorted(dates) and len(set(dates)) == len(dates)


def test_ptd_previous_period_is_the_previous_cut(real_cuts):
    """Spec §2.x: the source's 'Prev Chg %' for PTD is the PTD of the cut before. Checked on Iberia and on every service."""
    ev = views.evolution([stored(c) for c in real_cuts], "PTD")
    for k in range(1, len(real_cuts)):
        goals = real_cuts[k].goals
        src = float(goals[(goals["period_type"] == "PTD") & (goals["scope"] == "total")]["prev_chg"].iloc[0])
        assert ev["points"][k]["prev_cut_chg"] == pytest.approx(src, abs=1e-4), ev["cuts"][k]
        for _, g in goals[(goals["period_type"] == "PTD") & (goals["scope"] == "l3")].iterrows():
            series = ev["services"].get(g["l3"], [])
            if len(series) > k and series[k]["prev_cut_chg"] is not None and g["fte"] > 0 and g["prev_chg"] == g["prev_chg"]:
                assert series[k]["prev_cut_chg"] == pytest.approx(float(g["prev_chg"]), abs=2e-3), (ev["cuts"][k], g["l3"])


def test_qtd_previous_period_is_constant_within_the_quarter(real_cuts):
    """The QTD 'previous' is the prior quarter's close, so it does not move from cut to cut."""
    prevs = []
    for load in real_cuts:
        g = load.goals
        prevs.append(float(g[(g["period_type"] == "QTD") & (g["scope"] == "total")]["prev_chg"].iloc[0]))
    assert max(prevs) - min(prevs) < 1e-9, prevs


def test_first_cut_of_the_quarter_has_qtd_equal_to_ptd(real_cuts):
    """On the first cut of the quarter the quarter-to-date is the period-to-date."""
    first = stored(real_cuts[0])
    p = views.summary(first, "PTD")["total"]
    q = views.summary(first, "QTD")["total"]
    assert p["chg"] == pytest.approx(q["chg"]) and p["mon_var_kusd"] == pytest.approx(q["mon_var_kusd"])


def test_monetized_qtd_accumulates_the_ptd_of_each_cut(real_cuts):
    """QTD monetized ~ cumulative PTD monetized (within a few $K: the source re-rates between cuts)."""
    ev_p = views.evolution([stored(c) for c in real_cuts], "PTD")["points"]
    ev_q = views.evolution([stored(c) for c in real_cuts], "QTD")["points"]
    cum = 0.0
    for p, q in zip(ev_p, ev_q, strict=True):
        cum += p["mon_var_kusd"]
        assert q["mon_var_kusd"] == pytest.approx(cum, abs=max(10.0, 0.01 * abs(cum))), p["as_of"]


def test_history_api_on_real_cuts(real_cuts_repo):
    c = TestClient(create_app(real_cuts_repo))
    cuts = c.get("/api/cargable/cuts").json()
    assert len(cuts["cuts"]) >= 2 and cuts["current"] == cuts["cuts"][-1]["load_id"]
    for period in ("PTD", "QTD"):
        r = c.get("/api/cargable/evolution", params={"period": period})
        assert r.status_code == 200
        json.loads(r.text, parse_constant=lambda k: pytest.fail(f"non-strict JSON constant {k}"))
    first = cuts["cuts"][0]["as_of"]
    assert c.get("/api/cargable/summary", params={"as_of": first}).json()["as_of"] == first
