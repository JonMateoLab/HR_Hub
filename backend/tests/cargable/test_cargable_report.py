"""The report page on the synthetic pivot (no confidential data): filters by country and Org Unit L3, the L3 -> L4 switch, the
trend following the filters and the rule-based summary. The synthetic pivot: one service ``A`` with L4 ``X`` (17 FTE) and ``Y``
(2 FTE); only the two Leadership leaves (1 FTE each) carry a country (Spain, Portugal)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable import report, views
from app.cargable.api import create_app


def run(load, loads=None, period="PTD", country=None, l3=None):
    return report.report(load, loads or [load], period, country, l3)


# ---------- no filter: the same numbers as the other views
def test_without_filters_it_is_exactly_the_service_view_and_the_summary(syn):
    r = run(syn)
    sv, sm = views.by_service(syn, "PTD"), views.summary(syn, "PTD")
    assert r["label"] == "Iberia" and r["main"]["kind"] == "l3" and r["main"]["title"] == "Org Unit L3 (servicios)"
    assert r["main"]["rows"] == sv["rows"]
    assert r["headline"]["PTD"] == sm["total"]
    assert r["levels"]["rows"] == views.by_level(syn, "PTD")["rows"]
    assert r["headline"]["PTD"]["goal_source"] == "official"  # the root keeps its official target
    assert set(r["headline"]) == {"PTD", "QTD"} and r["category_labels"] == ["BD", "MD&I", "M&O", "S&U", "PD&R"]


def test_the_filters_offer_countries_and_visible_services(syn):
    assert run(syn)["filters"]["options"] == {"countries": ["Portugal", "Spain"], "l3": ["A"]}


# ---------- Org Unit L3 filter: the table switches to L4
def test_filtering_a_service_lists_its_l4_and_keeps_the_official_target(syn):
    r = run(syn, l3="A")
    assert r["label"] == "A" and r["main"]["kind"] == "l4" and r["main"]["title"] == "Org Unit L4 de A"
    assert [x["label"] for x in r["main"]["rows"]] == ["X", "Y"]  # biggest first
    assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"]) == pytest.approx(19)
    assert r["headline"]["PTD"]["goal_source"] == "official" and r["headline"]["PTD"]["goal"] == pytest.approx(0.85)
    assert all(x["goal_source"] != "official" for x in r["main"]["rows"])  # an L4 has no official target


def test_people_attached_to_the_service_itself_are_listed_as_direct(syn):
    fact = syn.fact.assign(l4=syn.fact["l4"].where(syn.fact["l4"] != "Y", None))  # the L4 «Y» becomes people of A itself
    r = run(type(syn)(syn.load_id, fact, syn.goals, syn.manifest, syn.dq), l3="A")
    assert [x["label"] for x in r["main"]["rows"]] == ["X", views.DIRECT]


# ---------- country filter: no official target any more
def test_filtering_a_country_uses_only_dynamic_goals(syn):
    r = run(syn, country="Spain")
    assert r["label"] == "Spain" and r["main"]["kind"] == "l3"
    assert r["headline"]["PTD"]["fte"] == pytest.approx(1)  # the Spanish Leadership leaf
    assert r["headline"]["PTD"]["goal_source"] == "dynamic" and r["headline"]["PTD"]["goal"] == pytest.approx(0.6)
    assert [x["label"] for x in r["main"]["rows"]] == ["A"] and r["main"]["rows"][0]["goal_source"] == "dynamic"


def test_both_filters_combine(syn):
    r = run(syn, country="Spain", l3="A")
    assert r["label"] == "A · Spain" and r["main"]["kind"] == "l4"
    assert [x["label"] for x in r["main"]["rows"]] == ["X"] and r["headline"]["PTD"]["fte"] == pytest.approx(1)
    assert r["headline"]["PTD"]["goal_source"] == "dynamic"


def test_the_country_table_ignores_the_country_filter_but_follows_the_service(syn):
    labels = [x["label"] for x in run(syn, country="Spain")["countries"]["rows"]]
    assert set(labels) == {"Spain", "Portugal", views.NO_DATA}  # the people with no country form «(sin dato)»
    only_a = run(syn, country="Spain", l3="A")["countries"]
    assert only_a["total"]["fte"] == pytest.approx(19) and sum(x["fte"] for x in only_a["rows"]) == pytest.approx(19)


# ---------- bad filters
@pytest.mark.parametrize("kw", [{"country": "Narnia"}, {"l3": "Nope"}])
def test_an_unknown_filter_is_refused(syn, kw):
    with pytest.raises(views.UnknownNode):
        run(syn, **kw)


def test_a_hidden_unit_cannot_be_chosen_nor_is_it_offered(syn, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - A\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    assert run(syn)["filters"]["options"]["l3"] == [] and run(syn)["main"]["rows"] == []
    with pytest.raises(views.UnknownNode):
        run(syn, l3="A")


# ---------- trend
def test_the_trend_has_one_point_per_cut_in_date_order(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    r = run(new, [new, old])
    pts = r["trend"]["points"]
    assert [p["as_of"] for p in pts] == ["2026-10-31", "2026-11-15"]  # not the order they were passed
    assert pts[0]["var_vs_prev_cut_pp"] is None and pts[1]["var_vs_prev_cut_pp"] is not None
    assert pts[-1]["chg"] == pytest.approx(r["headline"]["PTD"]["chg"])  # the last cut IS the headline


def test_the_trend_follows_the_filters(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    all_ = run(new, [new, old])["trend"]["points"]
    spain = run(new, [new, old], country="Spain")["trend"]["points"]
    assert [p["chg"] for p in spain] != [p["chg"] for p in all_]  # a different selection, a different line
    assert spain[-1]["chg"] == pytest.approx(run(new, [new, old], country="Spain")["headline"]["PTD"]["chg"])
    assert all(p["goal_source"] == "dynamic" for p in spain)


def test_a_cut_without_the_selection_is_a_gap_not_an_error(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    old_no_spain = type(old)(old.load_id, old.fact[old.fact["country"] != "Spain"], old.goals, old.manifest, old.dq)
    pts = run(new, [new, old_no_spain], country="Spain")["trend"]["points"]
    assert pts[0]["chg"] is None and pts[0]["fte"] is None and pts[1]["chg"] is not None
    assert pts[1]["var_vs_prev_cut_pp"] is None  # no previous reading to compare with


# ---------- rule-based summary
def test_the_summary_has_three_statements_built_from_the_page_figures(syn):
    r = run(syn)
    kinds = [s["kind"] for s in r["summary"]]
    assert kinds == ["position", "below", "above"]
    head = r["headline"]["PTD"]
    pos = r["summary"][0]["text"]
    assert "Iberia" in pos and "por debajo del" in pos and "objetivo" in pos
    assert views_pct(head["chg"]) in pos


def views_pct(x):
    from app.cargable.fmt import pct

    return pct(x)


def test_small_rows_are_not_headlines(syn):
    text = " ".join(s["text"] for s in run(syn, l3="A")["summary"])
    assert "X (17 FTE)" in text or "Ninguna fila" in text
    assert "Y (" not in text  # 2 FTE: in the table, not in the headlines


def test_a_dynamic_goal_is_called_an_estimate(syn):
    assert "estimado" in run(syn, country="Spain")["summary"][0]["text"]
    assert "estimado" not in run(syn)["summary"][0]["text"]  # the root has an official target


def test_the_period_changes_the_figures(syn):
    ptd, qtd = run(syn, period="PTD"), run(syn, period="QTD")
    assert ptd["period"] == "PTD" and qtd["period"] == "QTD" and ptd["trend"]["period"] != qtd["trend"]["period"]
    assert qtd["headline"]["QTD"]["mon_var_kusd"] == pytest.approx(ptd["headline"]["QTD"]["mon_var_kusd"])  # both periods always present


# ---------- API
def test_report_endpoint_filters_and_errors(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        ok = c.get("/api/cargable/report", params={"period": "PTD", "l3": "A", "country": "Spain"})
        assert ok.status_code == 200
        body = ok.json()
        assert body["label"] == "A · Spain" and body["filters"] == {"country": "Spain", "l3": "A", "options": body["filters"]["options"]}
        assert len(body["trend"]["points"]) == 1 and body["summary"]
        assert c.get("/api/cargable/report").status_code == 200  # all defaults
        assert c.get("/api/cargable/report", params={"l3": "Nope"}).status_code == 404
        assert c.get("/api/cargable/report", params={"country": "Narnia"}).status_code == 404
        assert c.get("/api/cargable/report", params={"period": "YTD"}).status_code == 422  # YTD does not exist in the source
        assert c.get("/api/cargable/report", params={"as_of": "2001-01-01"}).status_code == 404
