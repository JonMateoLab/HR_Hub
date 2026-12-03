"""Análisis entre cortes: cronicidad, mix frente a tasa, agregados que esconden y la lista de prioridad.

Lo que estos tests protegen:
* el primitivo ``by_node`` agrega el **subárbol**, no el camino exacto de la hoja, y da exactamente la misma cifra y el
  mismo objetivo que ``views`` (si no, dos pantallas del portal dirían cosas distintas del mismo nodo);
* la descomposición mix/tasa **suma la variación total**: los tres términos cuadran o el residuo lo dice;
* la cronicidad no confunde «lleva cinco cortes mal» con «ha caído hoy», y con menos de tres cortes no inventa tendencia;
* el ruido propio de un nodo no se calcula con dos cortes, y no cambia qué alertas saltan;
* las unidades ocultas no se nombran en ninguna de las cuatro salidas.
"""

from __future__ import annotations

import pytest

from app.cargable import analysis, views
from app.cargable.ingest import build_load
from app.cargable.repo import CargableRepository, StoredLoad
from tests.cargable.synthetic_detalle import DATE, make_raw

PERIODS = ("PTD", "QTD")


def _stored(raw, sha: str, name: str) -> StoredLoad:
    load = build_load(raw, sha, name)
    return StoredLoad(load.load_id, load.fact, load.goals, load.manifest, load.dq)


@pytest.fixture()
def syn_series() -> list[StoredLoad]:
    """Tres cortes sintéticos con el cargable bajando: 0,7 → 0,85 → 1,0 de escala, guardados DESORDENADOS a propósito."""
    return [
        _stored(make_raw(date=DATE, chg_scale=1.0), "c" * 64, "synthetic_261115.xlsx"),
        _stored(make_raw(date=DATE.replace(month=9, day=15), chg_scale=0.7), "a" * 64, "synthetic_260915.xlsx"),
        _stored(make_raw(date=DATE.replace(month=10, day=15), chg_scale=0.85), "b" * 64, "synthetic_261015.xlsx"),
    ]


# --- el primitivo: subárbol, no camino exacto ----------------------------------------------------------------------


@pytest.mark.parametrize("period", PERIODS)
def test_by_node_aggregates_the_subtree_and_matches_views(syn: StoredLoad, period: str) -> None:
    agg = analysis.by_node(syn, period).set_index("node_path")
    svc = {r["label"]: r for r in views.by_service(syn, period)["rows"]}
    assert svc, "el sintético debe tener al menos un servicio"
    for label, row in svc.items():
        node = agg.loc[label]
        assert float(node["chg"]) == pytest.approx(row["chg"], rel=1e-12)
        assert float(node["std_hrs"]) == pytest.approx(row["std_hrs"], rel=1e-12)
        assert float(node["fte"]) == pytest.approx(row["fte"], rel=1e-12)
        assert str(node["goal_source"]) == row["goal_source"]
        assert float(node["goal"]) == pytest.approx(row["goal"], rel=1e-12)


def test_depth_one_keeps_the_official_target(syn: StoredLoad) -> None:
    """Un nodo de profundidad 1 ES un servicio sin filtrar: objetivo OFICIAL. Más abajo, dinámico (spec §2.3)."""
    agg = analysis.by_node(syn, "PTD").set_index("node_path")
    assert str(agg.loc["A", "goal_source"]) == "official"
    assert str(agg.loc["A > X", "goal_source"]) == "dynamic"


def test_children_add_up_to_the_parent(syn: StoredLoad) -> None:
    agg = analysis.by_node(syn, "PTD").set_index("node_path")
    kids = [p for p in agg.index if p.startswith("A > ")]
    assert kids
    assert sum(float(agg.loc[k, "chg_hrs"]) for k in kids) == pytest.approx(float(agg.loc["A", "chg_hrs"]), rel=1e-9)
    assert sum(float(agg.loc[k, "std_hrs"]) for k in kids) == pytest.approx(float(agg.loc["A", "std_hrs"]), rel=1e-9)


def test_cheap_chargeability_equals_the_full_aggregation(syn: StoredLoad) -> None:
    """``chg_by_node`` es el atajo que usa ``volatility``: si no diera la MISMA cifra, el ruido sería de otro número."""
    full = analysis.by_node(syn, "PTD").set_index("node_path")["chg"]
    cheap = analysis.chg_by_node(syn, "PTD")
    for path, value in cheap.items():
        assert float(value) == pytest.approx(float(full.loc[path]), rel=1e-12), path


# --- cronicidad ------------------------------------------------------------------------------------------------------


def test_chronicity_reads_every_cut_in_date_order(syn_series: list[StoredLoad]) -> None:
    ch = analysis.chronicity(syn_series, "PTD", min_fte=0)
    assert ch["cuts"] == ["2026-09-15", "2026-10-15", "2026-11-15"]
    row = next(r for r in ch["rows"] if r["path"] == "A")
    assert [p["as_of"] for p in row["series"]] == ch["cuts"]
    assert row["cuts_present"] == 3


def test_chronicity_separates_chronic_from_improving(syn_series: list[StoredLoad]) -> None:
    """El sintético empeora hacia atrás: el cargable sube corte a corte, así que el gap MEJORA y nada es «nuevo»."""
    ch = analysis.chronicity(syn_series, "PTD", min_fte=0)
    row = next(r for r in ch["rows"] if r["path"] == "A")
    assert row["trend"]["label"] == "mejora"
    assert row["trend"]["change_pp"] > 0
    assert row["new"] is False
    assert ch["summary"]["new"] == 0


def test_a_single_cut_has_no_trend_and_no_noise(syn: StoredLoad) -> None:
    ch = analysis.chronicity([syn], "PTD", min_fte=0)
    row = ch["rows"][0]
    assert row["trend"]["change_pp"] is None and row["trend"]["label"] is None
    assert row["noise"]["sigma_pp"] is None and row["noise"]["within_noise"] is None
    assert row["cuts_present"] == 1


def test_small_nodes_are_left_out(syn_series: list[StoredLoad]) -> None:
    assert analysis.chronicity(syn_series, "PTD", min_fte=1_000)["rows"] == []


# --- mix frente a tasa -------------------------------------------------------------------------------------------


def test_mix_and_rate_add_up_to_the_total_change(syn_series: list[StoredLoad]) -> None:
    m = analysis.mix_vs_rate(syn_series, "PTD")
    assert m["available"] is True
    assert m["rate_pp"] + m["mix_pp"] + m["residual_pp"] == pytest.approx(m["change_pp"], abs=1e-9)
    assert m["residual_pp"] == pytest.approx(0.0, abs=1e-9), "sin altas ni bajas de unidades, el residuo es cero"


def test_rate_only_when_nothing_moves_weight(syn_series: list[StoredLoad]) -> None:
    """En el sintético solo cambia el cargable (las horas disponibles son iguales): todo el movimiento es TASA."""
    m = analysis.mix_vs_rate(syn_series, "PTD")
    assert m["mix_pp"] == pytest.approx(0.0, abs=1e-9)
    assert m["driver"] == "tasa"
    assert m["change_pp"] > 0


def test_mix_needs_two_cuts(syn: StoredLoad) -> None:
    m = analysis.mix_vs_rate([syn], "PTD")
    assert m["available"] is False and "dos cortes" in m["reason"]


# --- agregados que esconden y prioridad ------------------------------------------------------------------------


def test_misleading_reports_the_gross_internal_deficit(syn: StoredLoad) -> None:
    ml = analysis.misleading(syn, "PTD", min_fte=0, min_child_fte=0)
    row = next(r for r in ml["rows"] if r["path"] == "A")
    agg = analysis.by_node(syn, "PTD").set_index("node_path")
    kids = [p for p in agg.index if p.startswith("A > ")]
    expected = sum(min(0.0, float(agg.loc[k, "deficit_hrs"])) for k in kids)
    assert row["hidden_hrs"] == pytest.approx(expected, rel=1e-9)
    assert row["worst_child"]["path"].startswith("A > ")
    assert row["children_below"] <= row["children"]


def test_priorities_rank_by_sustained_hours_and_carry_the_reason(syn_series: list[StoredLoad]) -> None:
    pr = analysis.priorities(syn_series, "PTD", min_fte=0)
    assert pr["criterion"] == "persistent_hrs"
    assert pr["rows"], "con el cargable por debajo del objetivo debe haber al menos un nodo"
    for r in pr["rows"]:
        assert r["deficit_hrs"] < 0
        assert r["persistent_hrs"] == pytest.approx(r["deficit_hrs"] * r["cuts_below"] / r["cuts_present"], rel=1e-12)
        assert r["cuts_below_share"] <= 1.0
    assert pr["rows"] == sorted(pr["rows"], key=lambda r: r["persistent_hrs"])


def test_priorities_never_rank_a_node_above_its_goal(syn_series: list[StoredLoad]) -> None:
    assert all(r["var_pp"] is None or r["deficit_hrs"] < 0 for r in analysis.priorities(syn_series, "PTD", min_fte=0)["rows"])


# --- ruido propio -----------------------------------------------------------------------------------------------


def test_volatility_needs_three_cuts(syn_series: list[StoredLoad]) -> None:
    assert analysis.volatility(syn_series[:2], "PTD") == {}
    v = analysis.volatility(syn_series, "PTD")
    assert v, "con tres cortes hay dos saltos: ya se puede medir"
    assert v["A"]["cuts"] == 3
    assert v["A"]["sigma_pp"] >= 0.0


def test_noise_does_not_change_which_alerts_fire(syn_series: list[StoredLoad]) -> None:
    """El ruido INFORMA, no decide: mientras los umbrales no estén validados por negocio, no puede silenciar nada."""
    from app.cargable import alerts

    plain = alerts.evaluate(syn_series[-1], "PTD", previous=syn_series[-2])
    noisy = alerts.evaluate(syn_series[-1], "PTD", previous=syn_series[-2],
                            noise=analysis.volatility(syn_series, "PTD"))
    assert [a["id"] for a in plain["alerts"]] == [a["id"] for a in noisy["alerts"]]
    assert [a["severity"] for a in plain["alerts"]] == [a["severity"] for a in noisy["alerts"]]
    assert all(a["noise"] is None for a in plain["alerts"]), "sin ruido medido, el campo existe y es nulo"


# --- unidades ocultas y caché ------------------------------------------------------------------------------------


def test_hidden_units_are_never_named(syn_series: list[StoredLoad], monkeypatch) -> None:
    monkeypatch.setattr(views, "hidden_units", lambda path=None: frozenset({"A"}))
    monkeypatch.setattr(views, "is_hidden_path", lambda path: path == "A" or path.startswith("A > "))
    out = analysis.analyse(syn_series, "PTD")
    text = repr(out)
    assert '"A"' not in text and "'A'" not in text
    assert all(not r["path"].startswith("A") for r in out["chronicity"]["rows"])


def test_analyse_for_is_cached_by_the_set_of_cuts(syn_repo: CargableRepository) -> None:
    first = analysis.analyse_for(syn_repo, "PTD")
    assert analysis.analyse_for(syn_repo, "PTD") is first, "misma clave, mismo objeto: no se recalcula"
    assert analysis.analyse_for(syn_repo, "QTD") is not first
