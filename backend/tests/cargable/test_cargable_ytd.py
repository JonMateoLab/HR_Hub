"""El YTD encadenado: que sume lo que tiene que sumar y que diga de donde sale (ADR-0052).

El extracto solo trae PTD y QTD. El ejercicio se construye con el QTD del cierre de cada trimestre ya cerrado mas el
QTD del corte que se mira, asi que hay tres cosas que comprobar: que en el primer trimestre el YTD sale IDENTICO al
QTD (no hay nada que encadenar), que con dos trimestres las horas se suman y el FTE no, y que cuando a un trimestre
cerrado le falta su cierre la cifra lo advierte en vez de disimularlo.

TRACE: ADR-0052
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import pytest

from app.cargable import report, views, ytd
from app.cargable.ingest import build_load
from tests.cargable.conftest import stored
from tests.cargable.synthetic_detalle import DATE, make_raw

Q1_CLOSE = dt.date(2026, 11, 30)
DECEMBER = dt.datetime(2026, 12, 15)  # Q2 de FY27


def cut(when: dt.datetime, seed: str, *, chg_scale: float = 1.0):
    load = stored(build_load(make_raw(date=when, chg_scale=chg_scale), seed * 64, f"synthetic_{when:%y%m%d}.xlsx"))
    load.manifest["as_of"] = [when.date().isoformat()]
    return load


# ---------- el calendario del ejercicio
@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (dt.date(2026, 8, 31), (2026, 4)),  # ultimo dia de FY26
        (dt.date(2026, 9, 1), (2027, 1)),  # primer dia de FY27
        (dt.date(2026, 11, 30), (2027, 1)),
        (dt.date(2026, 12, 1), (2027, 2)),
        (dt.date(2027, 3, 1), (2027, 3)),
        (dt.date(2027, 8, 31), (2027, 4)),
    ],
)
def test_the_fiscal_year_starts_in_september(day, expected):
    assert ytd.fiscal_year_quarter(day) == expected


def test_a_quarter_ends_on_its_last_day():
    assert [ytd.quarter_end(2027, q) for q in (1, 2, 3, 4)] == [
        dt.date(2026, 11, 30), dt.date(2027, 2, 28), dt.date(2027, 5, 31), dt.date(2027, 8, 31)
    ]


# ---------- primer trimestre: no hay nada que encadenar
def test_in_the_first_quarter_the_year_is_the_quarter(syn):
    """Con cortes solo de Q1 el YTD es el QTD: misma cifra, mismo objetivo, misma tabla. Si aqui saliera otra cosa, el
    encadenado estaria inventando horas."""
    chained, basis = ytd.chain(syn, [syn])
    assert basis["chained_from"] == [str(ytd.as_of(syn))] and basis["complete"]
    assert "quarter to date" in basis["note"]
    q, y = views.summary(syn, "QTD")["total"], views.summary(chained, "YTD")["total"]
    for key in ("fte", "chg", "goal", "goal_source", "mon_var_kusd", "var_pp"):
        assert y[key] == pytest.approx(q[key]) if isinstance(q[key], float) else y[key] == q[key], key


def test_the_tables_of_the_year_are_the_tables_of_the_quarter(syn):
    chained, _ = ytd.chain(syn, [syn])
    q = report.report(syn, [syn], "QTD")
    y = report.report(chained, [chained], "YTD")
    for table in ("main", "levels", "countries"):
        assert [(r["label"], r["chg"]) for r in y[table]["rows"]] == [(r["label"], r["chg"]) for r in q[table]["rows"]]


# ---------- dos trimestres: las horas se suman, las personas no
def test_two_quarters_add_their_hours_and_keep_the_last_headcount():
    q1, q2 = cut(DATE, "a", chg_scale=0.9), cut(DECEMBER, "b")
    chained, basis = ytd.chain(q2, [q1, q2])
    assert basis["chained_from"] == ["2026-11-15", "2026-12-15"]
    a, b = views.summary(q1, "QTD")["total"], views.summary(q2, "QTD")["total"]
    y = views.summary(chained, "YTD")["total"]
    assert y["std_hrs"] == pytest.approx(a["std_hrs"] + b["std_hrs"])
    assert y["chg_hrs"] == pytest.approx(a["chg_hrs"] + b["chg_hrs"])
    assert y["chg"] == pytest.approx((a["chg_hrs"] + b["chg_hrs"]) / (a["std_hrs"] + b["std_hrs"]))
    assert y["fte"] == pytest.approx(b["fte"])  # la plantilla es la foto del corte, no se acumula
    assert y["prev_chg"] is None  # el anterior seria el YTD del ejercicio pasado: no esta en ningun corte


def test_of_a_closed_quarter_it_takes_its_last_cut():
    """Del trimestre cerrado vale SU ULTIMO corte, que es el que lo lleva entero acumulado, no el primero que haya."""
    mid, close, now = cut(dt.datetime(2026, 10, 31), "a"), cut(dt.datetime(2026, 11, 30), "b"), cut(DECEMBER, "c")
    chosen, missing = ytd.parts(now, [mid, close, now])
    assert [str(ytd.as_of(x)) for x in chosen] == ["2026-11-30", "2026-12-15"] and missing == []


# ---------- lo que falta se dice
def test_a_quarter_without_its_close_is_said_and_not_hidden():
    q2 = cut(DECEMBER, "b")
    _, basis = ytd.chain(q2, [cut(DATE, "a"), q2])  # el ultimo Q1 es el 15-nov, no el cierre del 30
    assert basis["complete"] is False
    assert "Q1" in basis["note"] and "short" in basis["note"]


def test_a_quarter_with_no_cut_at_all_is_also_said():
    march = cut(dt.datetime(2027, 3, 15), "c")  # Q3: faltan Q1 y Q2 enteros
    chosen, missing = ytd.parts(march, [march])
    assert len(chosen) == 1 and missing == [1, 2]
    assert "Q1, Q2" in ytd.chain(march, [march])[1]["note"]


# ---------- la ruta que lo usa
def test_prepare_leaves_the_source_periods_alone(syn):
    for period in views.PERIODS:
        load, loads, basis = ytd.prepare(syn, [syn], period)
        assert load is syn and loads == [syn] and basis is None


def test_prepare_chains_every_cut_so_the_trend_can_be_read_in_ytd():
    q1, q2 = cut(DATE, "a"), cut(DECEMBER, "b")
    load, loads, basis = ytd.prepare(q2, [q1, q2], "YTD")
    assert basis is not None
    assert all(not x.fact[x.fact["period_type"] == "YTD"].empty for x in loads)
    assert len(report.report(load, loads, "YTD")["trend"]["points"]) == 2


def test_the_source_keeps_its_own_rows_untouched(syn):
    """Encadenar anade un bloque: no toca ni una fila de las que trae el extracto."""
    chained, _ = ytd.chain(syn, [syn])
    for period in views.PERIODS:
        before = syn.fact[syn.fact["period_type"] == period]
        after = chained.fact[chained.fact["period_type"] == period]
        assert len(before) == len(after)
        assert before["chg_hrs"].sum() == pytest.approx(after["chg_hrs"].sum())


def test_an_unknown_period_is_still_refused(syn):
    with pytest.raises(ValueError, match="period must be one of"):
        views.summary(syn, "MTD")


def test_the_chained_load_is_a_copy(syn):
    chained, _ = ytd.chain(syn, [syn])
    assert chained is not syn and chained.load_id == syn.load_id
    assert replace(syn, fact=syn.fact).fact is syn.fact  # replace no copia los datos: el original sigue entero
    assert "YTD" not in set(syn.fact["period_type"].unique())
