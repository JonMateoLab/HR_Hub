"""Foco: el perímetro acumulable, el déficit en horas y la evidencia.

Lo que estos tests protegen:
* las filas del desglose SIEMPRE suman el nodo (si no, el recorrido engaña);
* Foco y ``views`` dan exactamente la misma cifra para el mismo recorte (una función, un punto de cálculo);
* un recorte NUNCA hereda el objetivo oficial (spec §2.3): en cuanto hay un filtro, el objetivo es el dinámico;
* la evidencia dice de dónde sale el número (numerador, denominador, filas, fichero).
"""

from __future__ import annotations

import pytest

from app.cargable import focus, views
from app.cargable.repo import StoredLoad

PERIODS = ("PTD", "QTD")


def _sum(rows: list[dict], key: str) -> float:
    return sum(r[key] or 0.0 for r in rows)


@pytest.mark.parametrize("period", PERIODS)
def test_rows_add_up_to_the_node(syn: StoredLoad, period: str) -> None:
    for by in focus.BREAKDOWNS:
        v = focus.focus(syn, period, None, by)
        node = v["node"]
        assert _sum(v["rows"], "chg_hrs") == pytest.approx(node["chg_hrs"], rel=1e-9)
        assert _sum(v["rows"], "std_hrs") == pytest.approx(node["std_hrs"], rel=1e-9)
        assert _sum(v["rows"], "fte") == pytest.approx(node["fte"], rel=1e-9)


def test_total_matches_views_summary(syn: StoredLoad) -> None:
    v = focus.focus(syn, "PTD", None, "org")
    s = views.summary(syn, "PTD")["total"]
    for key in ("chg", "goal", "var_pp", "mon_var_kusd", "fte", "std_hrs", "chg_hrs"):
        assert v["node"][key] == pytest.approx(s[key], rel=1e-12), key
    assert v["node"]["goal_source"] == s["goal_source"]


def test_org_breakdown_matches_views_by_service(syn: StoredLoad) -> None:
    rows = {r["label"]: r for r in focus.focus(syn, "PTD", None, "org")["rows"]}
    for r in views.by_service(syn, "PTD")["rows"]:
        assert rows[r["label"]]["chg"] == pytest.approx(r["chg"], rel=1e-12)
        assert rows[r["label"]]["goal_source"] == r["goal_source"]


def test_deficit_is_hours_not_points(syn: StoredLoad) -> None:
    """``deficit_hrs = chg_hrs − goal × std_hrs``, y su signo acompaña al del gap en pp."""
    for r in [*focus.focus(syn, "PTD", None, "org")["rows"], focus.focus(syn, "PTD", None, "org")["node"]]:
        if r["goal"] is None or not r["std_hrs"]:
            assert r["deficit_hrs"] is None
            continue
        assert r["deficit_hrs"] == pytest.approx(r["chg_hrs"] - r["goal"] * r["std_hrs"], rel=1e-9)
        assert (r["deficit_hrs"] < 0) == (r["var_pp_exact"] < 0)


def test_no_goal_means_no_deficit(syn: StoredLoad) -> None:
    for r in focus.focus(syn, "PTD", None, "level")["rows"]:
        if r["goal_source"] == "none":
            assert r["deficit_hrs"] is None


def test_a_filtered_perimeter_never_claims_the_official_target(syn: StoredLoad) -> None:
    """El objetivo oficial solo existe para la raíz y para un servicio sin filtrar (spec §2.3)."""
    assert focus.focus(syn, "PTD", None, "org")["node"]["goal_source"] == "official"
    first = focus.focus(syn, "PTD", None, "org")["rows"][0]["label"]
    assert focus.focus(syn, "PTD", first, "level")["node"]["goal_source"] == "official"
    levels = focus.focus(syn, "PTD", first, "level")["rows"]
    filtered = focus.focus(syn, "PTD", first, "country", {"level": levels[0]["label"]})
    assert filtered["node"]["goal_source"] != "official"


def test_filters_accumulate_and_shrink_the_perimeter(syn: StoredLoad) -> None:
    whole = focus.focus(syn, "PTD", None, "org")
    unit = whole["rows"][0]["label"]
    narrowed = focus.focus(syn, "PTD", unit, "level")
    assert narrowed["coverage"]["fte"] <= whole["coverage"]["fte"]
    assert narrowed["coverage"]["share"] <= 1.0  # el sintético tiene una sola unidad: la real se comprueba abajo
    assert narrowed["is_total"] is False
    assert [c["value"] for c in narrowed["filters"]] == [unit]

    level = narrowed["rows"][0]["label"]
    deeper = focus.focus(syn, "PTD", unit, "country", {"level": level})
    assert [c["value"] for c in deeper["filters"]] == [unit, level]
    assert deeper["coverage"]["fte"] <= narrowed["coverage"]["fte"]


def test_coverage_says_what_part_of_iberia_it_is(syn: StoredLoad) -> None:
    whole = focus.focus(syn, "PTD", None, "org")
    assert whole["is_total"] is True
    assert whole["coverage"]["share"] == pytest.approx(1.0)
    assert whole["coverage"]["scope_label"] == "Total Iberia"


def test_evidence_explains_the_number(syn: StoredLoad) -> None:
    v = focus.focus(syn, "PTD", None, "org")
    ev = v["node"]["evidence"]
    assert ev["numerator"]["value"] == pytest.approx(v["node"]["chg_hrs"])
    assert ev["denominator"]["value"] == pytest.approx(v["node"]["std_hrs"])
    assert ev["result"] == pytest.approx(ev["numerator"]["value"] / ev["denominator"]["value"])
    assert ev["rows"]["leaves"] > 0
    assert ev["rows"]["source_file"] == "synthetic.xlsx"
    assert ev["goal"]["source"] == v["node"]["goal_source"]
    assert ev["period"] == "PTD"


def test_evidence_lists_the_active_filters(syn: StoredLoad) -> None:
    unit = focus.focus(syn, "PTD", None, "org")["rows"][0]["label"]
    ev = focus.focus(syn, "PTD", unit, "level")["node"]["evidence"]
    assert [f["value"] for f in ev["filters"]] == [unit]


def test_three_measures_are_reported_together(syn: StoredLoad) -> None:
    r = focus.focus(syn, "PTD", None, "org")["rankings"]
    assert set(r["top"]) == set(focus.RANKINGS)
    assert isinstance(r["agree"], bool)


def test_hidden_units_stay_hidden(syn: StoredLoad) -> None:
    hidden = views.hidden_units()
    labels = {r["label"] for r in focus.focus(syn, "PTD", None, "org")["rows"]}
    assert not (labels & hidden)


def test_unknown_perimeter_is_an_error_not_an_empty_page(syn: StoredLoad) -> None:
    with pytest.raises(views.UnknownNode):
        focus.focus(syn, "PTD", "No existe esta unidad", "org")
    with pytest.raises(views.UnknownNode):
        focus.focus(syn, "PTD", None, "org", {"country": "Narnia"})


def test_rejects_an_unknown_breakdown(syn: StoredLoad) -> None:
    with pytest.raises(ValueError):
        focus.focus(syn, "PTD", None, "cliente")


@pytest.mark.data
def test_real_cut_focus_matches_the_official_report(real_stored: StoredLoad) -> None:
    """Con los datos reales, Foco sin filtros es el informe oficial del corte."""
    v = focus.focus(real_stored, "PTD", None, "org")
    assert v["node"]["chg"] == pytest.approx(0.8571, abs=5e-5)
    assert v["node"]["goal"] == pytest.approx(0.8615, abs=5e-5)
    assert v["node"]["goal_source"] == "official"
    assert v["node"]["fte"] == pytest.approx(9827, abs=1)
    assert v["node"]["mon_var_kusd"] == pytest.approx(-194.9, abs=0.1)
    assert _sum(v["rows"], "chg_hrs") == pytest.approx(v["node"]["chg_hrs"], rel=1e-9)


@pytest.mark.data
def test_real_cut_deep_perimeter_keeps_adding_up(real_stored: StoredLoad) -> None:
    v = focus.focus(real_stored, "PTD", "Digital Core > AI and Data", "country", {"level": "Senior Manager"})
    assert [c["value"] for c in v["filters"]] == ["Digital Core", "AI and Data", "Senior Manager"]
    assert v["coverage"]["share"] < 0.05
    assert v["node"]["goal_source"] != "official"
    assert _sum(v["rows"], "chg_hrs") == pytest.approx(v["node"]["chg_hrs"], rel=1e-9)
    assert v["node"]["evidence"]["rows"]["excel_rows"] is not None
