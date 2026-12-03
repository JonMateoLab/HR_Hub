"""El Resumen sobre el pivote sintetico (sin datos confidenciales): el PERIMETRO COMPARTIDO (un nodo del arbol mas los
filtros que se le acumulan, ADR-0050), la tabla principal bajando por el arbol, la tendencia siguiendo el perimetro y
el resumen por reglas. El pivote sintetico: un servicio ``A`` con L4 ``X`` (17 FTE) e ``Y`` (2 FTE); solo las dos
hojas de Leadership (1 FTE cada una) llevan pais (Spain, Portugal)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable import report, views
from app.cargable.api import create_app


def run(load, loads=None, period="PTD", path=None, **detalles):
    return report.report(load, loads or [load], period, path, detalles)


# ---------- no filter: the same numbers as the other views
def test_without_filters_it_is_exactly_the_service_view_and_the_summary(syn):
    r = run(syn)
    sv, sm = views.by_service(syn, "PTD"), views.summary(syn, "PTD")
    assert r["label"] == "Iberia" and r["main"]["kind"] == "node" and r["main"]["title"] == "Org Unit L3 (servicios)"
    # Las mismas filas que la vista de servicios: las cifras son las mismas, solo cambia con que se identifica cada
    # fila (su ruta en el arbol, no la columna `l3`), que es lo que hace que el perimetro sea uno solo.
    assert [_sin_clave(x) for x in r["main"]["rows"]] == [_sin_clave(x) for x in sv["rows"]]
    assert r["headline"]["PTD"] == sm["total"]
    assert r["levels"]["rows"] == views.by_level(syn, "PTD")["rows"]
    assert r["headline"]["PTD"]["goal_source"] == "official"  # the root keeps its official target
    assert set(r["headline"]) == {"PTD", "QTD"} and r["category_labels"] == ["BD", "MD&I", "M&O", "S&U", "PD&R"]


def _sin_clave(fila):
    """La fila sin lo que la identifica: `l3` en las vistas, `path` / `direct` en el Resumen."""
    return {k: v for k, v in fila.items() if k not in ("l3", "l4", "path", "direct")}


def test_the_filters_offer_every_dimension_and_only_visible_services(syn):
    opts = run(syn)["filters"]["options"]
    assert opts["country"] == ["Portugal", "Spain"] and opts["l3"] == ["A"]
    assert set(opts) == {"level", "country", "mgmt_level", "job_family", "industry", "l3"}


# ---------- Org Unit L3 filter: the table switches to L4
def test_filtering_a_service_lists_its_children_and_keeps_the_official_target(syn):
    r = run(syn, path="A")
    assert r["label"] == "A" and r["main"]["kind"] == "node" and r["main"]["title"] == "Dentro de A"
    assert [x["label"] for x in r["main"]["rows"]] == ["X", "Y"]  # biggest first
    assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"]) == pytest.approx(19)
    assert r["headline"]["PTD"]["goal_source"] == "official" and r["headline"]["PTD"]["goal"] == pytest.approx(0.85)
    assert all(x["goal_source"] != "official" for x in r["main"]["rows"])  # an L4 has no official target


def test_people_attached_to_the_service_itself_are_listed_as_direct(syn):
    # El L4 «Y» pasa a ser gente colgada de la propia A: sin L4 su rama del arbol se acorta hasta el servicio, que es
    # justo lo que escribe la ingesta (`ingest._node_path` une las columnas de organizacion que no estan vacias).
    es_y = syn.fact["l4"] == "Y"
    fact = syn.fact.assign(
        l4=syn.fact["l4"].where(~es_y, None),
        node_path=syn.fact["node_path"].where(~es_y, syn.fact["l3"]),
    )
    r = run(type(syn)(syn.load_id, fact, syn.goals, syn.manifest, syn.dq), path="A")
    assert [x["label"] for x in r["main"]["rows"]] == ["X", views.DIRECT]
    directos = next(x for x in r["main"]["rows"] if x["label"] == views.DIRECT)
    # Los «(directos)» son un trozo del servicio, no el servicio: nunca heredan su objetivo oficial.
    assert directos["goal_source"] != "official"


# ---------- country filter: no official target any more
def test_filtering_a_country_uses_only_dynamic_goals(syn):
    r = run(syn, country="Spain")
    assert r["label"] == "Spain" and r["main"]["kind"] == "node"
    assert r["headline"]["PTD"]["fte"] == pytest.approx(1)  # the Spanish Leadership leaf
    assert r["headline"]["PTD"]["goal_source"] == "dynamic" and r["headline"]["PTD"]["goal"] == pytest.approx(0.6)
    assert [x["label"] for x in r["main"]["rows"]] == ["A"] and r["main"]["rows"][0]["goal_source"] == "dynamic"


def test_both_filters_combine(syn):
    r = run(syn, path="A", country="Spain")
    assert r["label"] == "A · Spain" and r["main"]["kind"] == "node"
    assert [x["label"] for x in r["main"]["rows"]] == ["X"] and r["headline"]["PTD"]["fte"] == pytest.approx(1)
    assert r["headline"]["PTD"]["goal_source"] == "dynamic"


def test_the_country_table_ignores_the_country_filter_but_follows_the_service(syn):
    labels = [x["label"] for x in run(syn, country="Spain")["countries"]["rows"]]
    assert set(labels) == {"Spain", "Portugal", views.NO_DATA}  # the people with no country form «(sin dato)»
    only_a = run(syn, path="A", country="Spain")["countries"]
    assert only_a["total"]["fte"] == pytest.approx(19) and sum(x["fte"] for x in only_a["rows"]) == pytest.approx(19)


# ---------- bad filters
@pytest.mark.parametrize("kw", [{"country": "Narnia"}, {"path": "Nope"}])
def test_an_unknown_filter_is_refused(syn, kw):
    with pytest.raises(views.UnknownNode):
        run(syn, **kw)


def test_a_hidden_unit_cannot_be_chosen_nor_is_it_offered(syn, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - A\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    assert run(syn)["filters"]["options"]["l3"] == [] and run(syn)["main"]["rows"] == []
    with pytest.raises(views.UnknownNode):
        run(syn, path="A")  # tampoco se alcanza escribiendo su ruta (perimeter.check)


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
    text = " ".join(s["text"] for s in run(syn, path="A")["summary"])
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
        ok = c.get("/api/cargable/report", params={"period": "PTD", "path": "A", "country": "Spain"})
        assert ok.status_code == 200
        body = ok.json()
        assert body["label"] == "A · Spain" and body["filters"]["path"] == "A"
        assert body["filters"]["details"]["country"] == "Spain" and body["filters"]["details"]["level"] is None
        assert [(c_["key"], c_["value"]) for c_ in body["filters"]["chips"]] == [("path", "A"), ("country", "Spain")]
        assert len(body["trend"]["points"]) == 1 and body["summary"]
        assert c.get("/api/cargable/report").status_code == 200  # all defaults
        assert c.get("/api/cargable/report", params={"path": "Nope"}).status_code == 404
        assert c.get("/api/cargable/report", params={"country": "Narnia"}).status_code == 404
        assert c.get("/api/cargable/report", params={"period": "YTD"}).status_code == 422  # YTD does not exist in the source
        assert c.get("/api/cargable/report", params={"as_of": "2001-01-01"}).status_code == 404
