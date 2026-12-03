"""Quality alerts on the five real cuts (15/09 to 15/11). Skips with an explicit reason when fewer than two cuts exist."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.cargable.quality import evaluate_quality
from tests.cargable.conftest import stored

pytestmark = pytest.mark.data

CROSS_CUT = ["fte-total-change", "unit-fte-change", "prev-source-mismatch", "official-target-change"]
INFRA = "Supply Chain and Engineering > Infra & Capital Projects Engineering > Infra & Capital Projects Engineering"
KEEPLER = "Digital Core > AI and Data > Keepler"


@pytest.fixture(scope="module")
def results(real_cuts):
    loads = [stored(c) for c in real_cuts]
    out = {}
    for i, ld in enumerate(loads):
        out[ld.manifest["as_of"][0]] = (ld, evaluate_quality(ld, previous=loads[i - 1] if i else None))
    return out


def rule(r, rid, period=None):
    return [a for a in r["alerts"] if a["rule"] == rid and (period is None or a["period"] == period)]


def test_every_cut_evaluates_and_the_first_one_cannot_be_compared(results):
    dates = list(results)
    for i, (as_of, (_, r)) in enumerate(results.items()):
        json.dumps(r, allow_nan=False)
        assert r["as_of"] == as_of and r["previous_as_of"] == (dates[i - 1] if i else None)
        assert sorted(r["summary"]["rules_not_evaluated"]) == (sorted(CROSS_CUT) if i == 0 else [])
        assert len({a["id"] for a in r["alerts"]}) == len(r["alerts"])


def test_the_october_headcount_drop_is_detected(results):
    """15/10: Iberia loses 6.1 % of its headcount, almost all in one Supply Chain unit."""
    _, r = results["2026-10-15"]
    (t,) = rule(r, "fte-total-change")
    assert t["severity"] == "ALERTA" and t["value"] == pytest.approx(0.0607, abs=5e-4)
    assert t["evidence"]["services"][0]["l3"] == "Supply Chain and Engineering"
    unit = next(a for a in rule(r, "unit-fte-change") if a["key"] == INFRA)
    assert unit["severity"] == "ALERTA" and unit["evidence"]["event"] == "drops"
    assert unit["evidence"]["delta"] == pytest.approx(-628.6, abs=0.1)


def test_keepler_arrival_is_detected_once_and_not_repeated_on_its_parents(results):
    """15/11: Keepler (215.8 FTE) appears; its parents move by the same amount and must not be reported again."""
    _, r = results["2026-11-15"]
    keys = {a["key"]: a for a in rule(r, "unit-fte-change")}
    assert keys[KEEPLER]["severity"] == "ALERTA" and keys[KEEPLER]["evidence"]["event"] == "appears"
    assert keys[KEEPLER]["value"] == pytest.approx(215.85, abs=0.01)
    assert "Digital Core > AI and Data" not in keys and "Digital Core" not in keys
    (t,) = rule(r, "fte-total-change")
    assert t["severity"] == "REVISAR" and t["value"] == pytest.approx(0.0183, abs=5e-4)  # the report: +177 FTE


def test_ordinary_cuts_do_not_raise_headcount_alerts(results):
    for as_of in ("2026-09-30", "2026-10-31"):
        _, r = results[as_of]
        assert rule(r, "fte-total-change") == [] and rule(r, "unit-fte-change") == [], as_of


def test_the_integrity_checks_stay_quiet_on_consistent_data(results):
    """The source's previous values and official targets are consistent across the real cuts (0.0000 pp apart)."""
    for as_of, (_, r) in results.items():
        assert rule(r, "prev-source-mismatch") == [] and rule(r, "official-target-change") == [], as_of


def test_single_cut_rules_never_reach_alerta_on_the_real_history(results):
    """Calibration guard: with these thresholds the real data produces REVISAR/INFO findings only for single-cut rules.
    ``unit-with-people`` is the deliberate exception: any person in a unit that must have none is an ALERTA by design."""
    for as_of, (_, r) in results.items():
        bad = [a["rule"] for a in r["alerts"] if a["severity"] == "ALERTA" and a["rule"] not in [*CROSS_CUT, "unit-with-people"]]
        assert bad == [], (as_of, bad)


def test_commercial_has_people_only_in_the_two_cuts_where_it_really_did(results):
    """Commercial must have no people: it had them in the PTD of 15/09 and 15/10 (an ALERTA, with no figure shown); the other
    cuts are quiet."""
    for as_of, (_, r) in results.items():
        found = rule(r, "unit-with-people")
        if as_of in ("2026-09-15", "2026-10-15"):
            (a,) = found
            assert a["severity"] == "ALERTA" and a["key"] == "Commercial" and a["period"] == "PTD", as_of
            assert a["value"] == 1.0 and a["evidence"] == {"unit": "Commercial"} and not any(ch.isdigit() for ch in a["message"]), as_of
        else:
            assert found == [], as_of


def test_not_assigned_share_matches_an_independent_recount(results):
    for as_of, (ld, r) in results.items():
        d = ld.fact[ld.fact["period_type"] == "PTD"]
        want = d.loc[d["industry"] == "Not Assigned", "fte"].sum() / d["fte"].sum()
        (a,) = rule(r, "not-assigned-share")
        assert a["value"] == pytest.approx(want, abs=1e-12) and a["severity"] == "REVISAR", as_of
    a = rule(results["2026-11-15"][1], "not-assigned-share")[0]
    assert a["evidence"]["fte"] == pytest.approx(584.4, abs=0.1) and a["evidence"]["mon_var_kusd"] == pytest.approx(-196.5, abs=0.06)


def test_negative_values_and_qtd_hours_match_independent_counts(results):
    for as_of, (ld, r) in results.items():
        for period in ("PTD", "QTD"):
            d = ld.fact[ld.fact["period_type"] == period]
            n = int(((d["fte"] < 0) | (d["std_hrs"] < 0) | (d["chg_hrs"] < 0)).sum())
            got = rule(r, "negative-values", period)
            assert (got[0]["value"] if got else 0) == n, (as_of, period)
    ld, r = results["2026-10-15"]
    d = ld.fact[ld.fact["period_type"] == "QTD"]
    gone = d[(d["fte"].fillna(0) == 0) & (d["chg_hrs"].fillna(0) > 0)]
    (a,) = rule(r, "qtd-hours-without-fte")
    assert a["value"] == pytest.approx(gone["std_hrs"].sum() / d["std_hrs"].sum(), abs=1e-12)
    assert a["severity"] == "REVISAR" and a["value"] == pytest.approx(0.0492, abs=5e-4)  # 4.9 % after the unit left


def test_no_goal_share_matches_an_independent_recount(results):
    ld, r = results["2026-11-15"]
    d = ld.fact[ld.fact["period_type"] == "PTD"]
    none = d[d["chg"].notna() & d["dynamic_goal"].isna() & d["official_target"].isna()]
    (a,) = rule(r, "no-goal", "PTD")
    assert a["value"] == pytest.approx(none["fte"].sum() / d["fte"].sum(), abs=1e-12) and a["severity"] == "INFO"
    assert sum(t["fte"] for t in a["evidence"]["top_nodes"]) <= none["fte"].sum() + 1e-9


def test_api_quality_alerts_on_the_real_cuts(real_cuts_repo):
    c = TestClient(create_app(real_cuts_repo))
    r = c.get("/api/cargable/quality/alerts").json()
    assert r["as_of"] == "2026-11-15" and r["previous_as_of"] == "2026-10-31"
    assert any(a["key"] == KEEPLER for a in r["alerts"] if a["rule"] == "unit-fte-change")
    json.loads(c.get("/api/cargable/quality/alerts").text, parse_constant=lambda k: pytest.fail(f"non-strict {k}"))
    first = c.get("/api/cargable/quality/alerts", params={"as_of": "2026-09-15"}).json()
    assert first["previous_as_of"] is None and sorted(first["summary"]["rules_not_evaluated"]) == sorted(CROSS_CUT)
