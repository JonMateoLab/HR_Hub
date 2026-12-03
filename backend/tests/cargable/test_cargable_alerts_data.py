"""Alerts on the real Detalle (15/11/2026) checked against what the official report says. Skips if the source is missing."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable import views
from app.cargable.alerts import evaluate
from app.cargable.api import create_app

pytestmark = pytest.mark.data

# Services the 15/11 report lists as BELOW target (HTML "Areas below target" + service table in red)
HTML_RED_SERVICES = {"Industry and Enterprise", "Supply Chain and Engineering", "Song", "Finance", "Client Groups"}


def by_key(r):
    return {(a["kind"], a["path"]): a for a in r["alerts"]}


def test_services_below_target_in_the_report_are_alerted(real_stored):
    ptd = by_key(evaluate(real_stored, "PTD"))
    assert HTML_RED_SERVICES <= {p for (k, p) in ptd if k == "service"}
    assert ptd[("service", "Finance")]["goal_source"] == "official"  # services carry the official target


def test_keepler_is_found_as_the_cause_of_ai_and_data(real_stored):
    """The report explains the PTD drag with the Keepler incorporation: the engine must reach it from the data alone."""
    a = by_key(evaluate(real_stored, "PTD"))[("unit", "Digital Core > AI and Data")]
    assert a["severity"] == "ALERTA" and a["goal_is_estimate"] is True
    top = a["cause"]["top_children"][0]
    assert top["label"] == "Keepler" and round(top["mon_var_kusd"], 1) == -100.4
    assert a["cause"]["category"]["category"] == "S&U"  # suspended / unassigned time is the excess


def test_qtd_biggest_drag_is_industry_and_enterprise(real_stored):
    r = evaluate(real_stored, "QTD")
    a = by_key(r)[("service", "Industry and Enterprise")]
    assert a["mon_var_kusd"] == pytest.approx(-1250.0, abs=0.06)  # HTML: -$1,250.0K, highest QTD drag in the service mix
    assert min(x["mon_var_kusd"] for x in r["alerts"] if x["kind"] == "service") == a["mon_var_kusd"]


@pytest.mark.parametrize("period", ["PTD", "QTD"])
def test_every_alert_is_well_formed(real_stored, period):
    r = evaluate(real_stored, period)
    assert r["alerts"], "the real data must raise exceptions"
    ids = [a["id"] for a in r["alerts"]]
    assert len(ids) == len(set(ids))
    for a in r["alerts"]:
        assert a["provisional"] is True and a["hits"] and a["action"]
        assert a["goal_source"] in {"official", "dynamic"}  # 'none' is never evaluated
        assert a["var_pp_exact"] is None or a["var_pp_exact"] <= 0 or a["mon_var_kusd"] < 0
        if a["kind"] == "unit":
            assert " > " in a["label"]  # ambiguous names ("AI and Data") always carry their parent
    json.loads(json.dumps(r, allow_nan=False))
    # Un nodo sin nadie ya no entra en el recorrido (ADR-0053): los 15 «Sin objetivo» de este corte eran unidades
    # vacias, asi que ese contador baja a 0 sin que cambie NADA mas (21 alertas y 121 nodos evaluados, antes y
    # despues). Lo que se sigue comprobando es que el motor no inventa un objetivo: cada salto tiene su contador, y
    # ninguna alerta sale con goal_source 'none' (arriba).
    assert set(r["summary"]["skipped"]) == {"no_goal", "small", "below_min_abs", "no_previous_value"}
    assert r["summary"]["evaluated"] > 0 and r["summary"]["skipped"]["small"] > 0


# ---------- against the previous cut (rule chg-vs-prev-cut), every consecutive pair of real cuts
PREV_RULE = "chg-vs-prev-cut"
PREV_THRESHOLD = {"PTD": -2.0, "QTD": -0.75}  # the 'revisar' thresholds of alerts.yaml


@pytest.fixture(scope="module")
def prev_results(real_cuts):
    from tests.cargable.conftest import stored

    loads = [stored(c) for c in real_cuts]
    out = {}
    for cur, prev in zip(loads[1:], loads[:-1], strict=True):
        for period in ("PTD", "QTD"):
            out[(cur.manifest["as_of"][0], period)] = (cur, prev, evaluate(cur, period, previous=prev))
    return out


def _chg(load, period, kind, path):
    f = load.fact[load.fact["period_type"] == period]
    if kind == "level":
        f = f[f["level"] == path.split(":", 1)[1]]
    else:
        f = f[(f["node_path"] == path) | f["node_path"].str.startswith(path + " > ")]
    return f["chg_hrs"].sum() / f["std_hrs"].sum()


def test_every_previous_cut_alert_is_exact_and_over_its_threshold(prev_results):
    """Each hit is recomputed from the facts of both cuts with an independent pandas expression."""
    checked = 0
    for (as_of, period), (cur, prev, r) in prev_results.items():
        assert r["summary"]["previous_as_of"] == prev.manifest["as_of"][0], as_of
        for a in r["alerts"]:
            for h in (h for h in a["hits"] if h["rule"] == PREV_RULE):
                want = (_chg(cur, period, a["kind"], a["path"]) - _chg(prev, period, a["kind"], a["path"])) * 100
                assert h["value"] == pytest.approx(want, abs=1e-9), (as_of, period, a["path"])
                assert h["value"] <= PREV_THRESHOLD[period]
                assert a["cause_prev"]["prev_chg"] == pytest.approx(_chg(prev, period, a["kind"], a["path"]), abs=1e-9)
                checked += 1
    assert checked > 10  # the real history does contain drops: this is not vacuous


def test_client_groups_drop_matches_the_report(prev_results):
    """HTML 15/11: Client Groups -3.2pp vs previous period; the engine also says where it comes from."""
    cur, prev, r = prev_results[("2026-11-15", "PTD")]
    a = by_key(r)[("service", "Client Groups")]
    h = next(h for h in a["hits"] if h["rule"] == PREV_RULE)
    assert h["value"] == pytest.approx(-3.19, abs=0.01)
    assert round(a["cause_prev"]["prev_chg"] * 100, 1) == 43.0 and round(a["chg"] * 100, 1) == 39.8
    assert a["cause_prev"]["top_children"][0]["label"] == "FS"


def test_service_drops_equal_the_evolution_series(prev_results, real_cuts):
    from tests.cargable.conftest import stored

    ev = views.evolution([stored(c) for c in real_cuts], "PTD")
    for (as_of, period), (_, _, r) in prev_results.items():
        if period != "PTD":
            continue
        k = ev["cuts"].index(as_of)
        for a in r["alerts"]:
            if a["kind"] != "service":
                continue
            for h in (h for h in a["hits"] if h["rule"] == PREV_RULE):
                pts = ev["services"][a["path"]]
                assert h["value"] == pytest.approx((pts[k]["chg"] - pts[k - 1]["chg"]) * 100, abs=1e-9)


def test_first_cut_cannot_be_compared(real_cuts):
    from tests.cargable.conftest import stored

    r = evaluate(stored(real_cuts[0]), "PTD")
    assert r["summary"]["rules_not_evaluated"] == {PREV_RULE: "no previous cut"} and r["summary"]["previous_as_of"] is None


def test_api_alerts_use_the_previous_real_cut(real_cuts_repo):
    c = TestClient(create_app(real_cuts_repo))
    r = c.get("/api/cargable/alerts", params={"period": "PTD"}).json()
    cuts = real_cuts_repo.cuts()
    assert r["as_of"] == cuts[-1]["as_of"] and r["summary"]["previous_as_of"] == cuts[-2]["as_of"]
    assert r["summary"]["by_rule"][PREV_RULE] >= 0 and r["summary"]["rules_not_evaluated"] == {}


def test_api_alerts_on_real_load(real_repo):
    c = TestClient(create_app(real_repo))
    for p in ("PTD", "QTD"):
        r = c.get("/api/cargable/alerts", params={"period": p})
        assert r.status_code == 200
        json.loads(r.text, parse_constant=lambda k: pytest.fail(f"non-strict JSON constant {k}"))
