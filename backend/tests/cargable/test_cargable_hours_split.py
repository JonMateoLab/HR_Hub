"""El split de una categoría de horas: dónde se concentran y cómo se mueven entre cortes.

Lo que protegen estos tests:
* las filas de cada dimensión **suman las horas del nodo** (si no, el split estaría escondiendo horas);
* ``pct`` y ``share`` NO son la misma cifra y cada una dice lo suyo: el peso dentro de la fila y la parte del nodo;
* los escalafones salen en su orden y las demás dimensiones de más horas a menos;
* la serie por cortes va en orden de fecha y **se salta** un corte donde el nodo no existía, en vez de inventarlo;
* la ausencia se puede recorrer igual, pero viaja marcada como lo que es: fuera de la base de horas;
* las unidades ocultas no se nombran.
"""

from __future__ import annotations

import pytest

from app.cargable import views
from app.cargable.ingest import build_load
from app.cargable.repo import CargableRepository, StoredLoad
from tests.cargable.synthetic_detalle import DATE, make_raw

ALL_DIMS = ("org", "level", "mgmt_level", "country", "job_family", "industry")


@pytest.fixture()
def syn_series(syn: StoredLoad) -> list[StoredLoad]:
    """Dos cortes: el de siempre y uno anterior, para la serie."""
    older = build_load(make_raw(date=DATE.replace(month=10, day=15), chg_scale=0.8), "b" * 64, "synthetic_261015.xlsx")
    return [StoredLoad(older.load_id, older.fact, older.goals, older.manifest, older.dq), syn]


def test_every_dimension_adds_up_to_the_node(syn: StoredLoad) -> None:
    r = views.hours_split(syn, [syn], "PTD", "S&U")
    assert r["node"]["hours"] > 0
    for block in r["by"]:
        total = sum(x["hours"] for x in block["rows"])
        assert total == pytest.approx(r["node"]["hours"], rel=1e-9), block["key"]
        shares = [x["share"] for x in block["rows"] if x["share"] is not None]
        assert sum(shares) == pytest.approx(1.0, rel=1e-9), block["key"]
    assert [b["key"] for b in r["by"]] == list(ALL_DIMS)


def test_pct_is_the_weight_inside_the_row_and_share_is_the_part_of_the_node(syn: StoredLoad) -> None:
    """Dos cifras distintas a propósito: una fila pequeña puede tener el porcentaje más alto y pesar poco en el total."""
    r = views.hours_split(syn, [syn], "PTD", "S&U")
    rows = {x["label"]: x for x in next(b for b in r["by"] if b["key"] == "level")["rows"]}
    for x in rows.values():
        assert x["pct"] == pytest.approx(x["hours"] / x["std_hrs"], rel=1e-9)
        assert x["share"] == pytest.approx(x["hours"] / r["node"]["hours"], rel=1e-9)


def test_the_ladder_keeps_its_order_and_the_rest_goes_by_hours(syn: StoredLoad) -> None:
    r = views.hours_split(syn, [syn], "PTD", "S&U")
    levels = [x["label"] for x in next(b for b in r["by"] if b["key"] == "level")["rows"]]
    assert levels == ["Manager", "Analyst", "Leadership"], "el escalafón manda, no las horas"
    for key in ("org", "country", "industry", "job_family"):
        hours = [x["hours"] for x in next(b for b in r["by"] if b["key"] == key)["rows"]]
        assert hours == sorted(hours, reverse=True), key


def test_a_category_with_no_hours_still_answers(syn: StoredLoad) -> None:
    """En el sintético todo el tiempo no cargable es S&U: BD existe y vale cero, que no es lo mismo que no existir."""
    r = views.hours_split(syn, [syn], "PTD", "BD")
    assert r["node"]["hours"] == 0
    assert r["node"]["pct"] == 0
    assert all(x["share"] is None for b in r["by"] for x in b["rows"]), "sin horas no hay reparto que enseñar"


def test_absence_travels_marked_as_outside_the_base(syn: StoredLoad) -> None:
    assert views.hours_split(syn, [syn], "PTD", "Ausencia")["category"]["outside_base"] is True
    assert views.hours_split(syn, [syn], "PTD", "S&U")["category"]["outside_base"] is False


def test_an_unknown_category_is_refused(syn: StoredLoad) -> None:
    with pytest.raises(ValueError, match="category must be one of"):
        views.hours_split(syn, [syn], "PTD", "Cafe")


def test_the_series_is_in_date_order(syn_series: list[StoredLoad]) -> None:
    r = views.hours_split(syn_series[-1], syn_series, "PTD", "S&U")
    assert [c["as_of"] for c in r["cuts"]] == ["2026-10-15", "2026-11-15"]
    assert all(c["hours"] is not None and c["pct"] is not None for c in r["cuts"])


def test_a_cut_without_the_node_is_skipped_not_invented(syn: StoredLoad) -> None:
    """Si el nodo no existía en aquel corte, la serie no lo rellena con un cero: lo deja fuera."""
    r = views.hours_split(syn, [syn], "PTD", "S&U", path="A > X")
    assert len(r["cuts"]) == 1
    assert r["path"] == "A > X" and r["scope_label"] == "X"


def test_hidden_units_are_never_named(syn: StoredLoad, monkeypatch) -> None:
    monkeypatch.setattr(views, "hidden_units", lambda path=None: frozenset({"A"}))
    r = views.hours_split(syn, [syn], "PTD", "S&U")
    assert all(x["label"] != "A" for x in next(b for b in r["by"] if b["key"] == "org")["rows"])


def test_the_node_figure_matches_the_views_of_the_portal(syn: StoredLoad) -> None:
    """La misma cifra que enseña «a dónde van las horas» en Foco y en Resumen: una sola fuente."""
    r = views.hours_split(syn, [syn], "PTD", "S&U")
    assert r["node"]["pct"] == pytest.approx(views.summary(syn, "PTD")["categories"]["S&U"]["pct"], rel=1e-9)
    assert r["node"]["hours"] == pytest.approx(views.summary(syn, "PTD")["categories"]["S&U"]["hours"], rel=1e-9)


def test_the_split_says_where_it_stops(syn_repo: CargableRepository) -> None:
    """El extracto no trae cliente: la pantalla lo dice en vez de dejar buscando un detalle que no existe."""
    load = syn_repo.get(syn_repo.cuts()[-1]["load_id"])
    assert views.hours_split(load, [load], "PTD", "S&U")["deepest"] == "industry"
