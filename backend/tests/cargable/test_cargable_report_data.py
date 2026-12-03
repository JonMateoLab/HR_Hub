"""The report page on the REAL 15/11 cut. The reference numbers are the official report's (``email_productivity_iberia_261115.html``):
Spain 8,831 FTE 85.4 %, Portugal 970 FTE 87.7 %, Andorra 26 FTE 89.6 % (PTD). Skipped when the confidential sources are not present."""

from __future__ import annotations

import pytest

from app.cargable import perimeter, report, views


@pytest.fixture(scope="module")
def loads(real_cuts):
    from tests.cargable.conftest import stored

    return [stored(c) for c in real_cuts]


@pytest.fixture(scope="module")
def cur(loads):
    return next(ld for ld in loads if ld.manifest["as_of"][0] == "2026-11-15")


def _sin_clave(fila):
    """La fila sin lo que la identifica: `l3` en las vistas, `path` / `direct` en el Resumen (ADR-0050)."""
    return {k: v for k, v in fila.items() if k not in ("l3", "l4", "path", "direct")}


def test_no_filter_matches_the_service_view_and_the_summary(cur, loads):
    r = report.report(cur, loads, "PTD")
    # Cifra a cifra, las mismas filas que la vista de servicios: el perimetro cambia COMO se identifica una fila
    # (su ruta en el arbol en vez de la columna `l3`), nunca lo que vale.
    assert [_sin_clave(x) for x in r["main"]["rows"]] == [_sin_clave(x) for x in views.by_service(cur, "PTD")["rows"]]
    assert r["headline"]["PTD"] == views.summary(cur, "PTD")["total"]
    assert r["trend"]["points"][-1]["chg"] == pytest.approx(r["headline"]["PTD"]["chg"])


def test_the_country_table_matches_the_official_report(cur, loads):
    rows = {x["label"]: x for x in report.report(cur, loads, "PTD")["countries"]["rows"]}
    for name, fte, chg in (("Spain", 8831, 0.854), ("Portugal", 970, 0.877), ("Andorra", 26, 0.896)):
        assert rows[name]["fte"] == pytest.approx(fte, abs=0.6) and rows[name]["chg"] == pytest.approx(chg, abs=0.0006), name


def test_filtering_one_country_gives_its_official_headline(cur, loads):
    for name, fte, chg in (("Spain", 8831, 0.854), ("Portugal", 970, 0.877)):
        h = report.report(cur, loads, "PTD", None, {"country": name})["headline"]["PTD"]
        assert h["fte"] == pytest.approx(fte, abs=0.6) and h["chg"] == pytest.approx(chg, abs=0.0006) and h["goal_source"] == "dynamic", name


def test_a_service_lists_its_children_and_matches_the_service_row(cur, loads):
    r = report.report(cur, loads, "PTD", "Digital Core")
    svc = next(x for x in views.by_service(cur, "PTD")["rows"] if x["label"] == "Digital Core")
    assert r["main"]["kind"] == "node" and r["main"]["title"] == "Dentro de Digital Core" and len(r["main"]["rows"]) > 5
    assert r["headline"]["PTD"]["chg"] == pytest.approx(svc["chg"]) and r["headline"]["PTD"]["goal"] == pytest.approx(svc["goal"])
    assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(svc["fte"])  # the L4 add up to the service


def test_countries_partition_every_service(cur, loads):
    for l3 in perimeter.options(cur, "PTD", None, perimeter.normalize(None))["l3"]:
        r = report.report(cur, loads, "PTD", l3)
        assert sum(x["fte"] for x in r["countries"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"]), l3


def test_both_filters_and_the_trend_over_the_five_cuts(cur, loads):
    r = report.report(cur, loads, "PTD", "Digital Core", {"country": "Portugal"})
    assert r["label"] == "Digital Core · Portugal" and 500 < r["headline"]["PTD"]["fte"] < 560
    assert [p["as_of"] for p in r["trend"]["points"]][0] == "2026-09-15" and len(r["trend"]["points"]) == 5
    assert all(p["chg"] is not None for p in r["trend"]["points"])


def test_a_combination_with_no_data_is_refused_clearly(cur, loads):
    with pytest.raises(views.UnknownNode, match="Sin filas"):
        report.report(cur, loads, "PTD", "Song", {"country": "Andorra"})


def test_commercial_and_strategy_never_appear(cur, loads):
    r = report.report(cur, loads, "QTD")
    text = str([r["main"], r["levels"], r["countries"], r["filters"], r["summary"]])
    assert "Commercial" not in text and "Strategy & Consulting" not in text


def test_consulta_hours_evolution_matches_the_summary_and_the_official_report(cur, loads):
    """«¿Cómo ha evolucionado las horas de M&O?» on the real cuts: the last cut's hours are the summary's, and the share is the
    report's 0.4 % (PTD)."""
    from app.cargable import ask

    class Repo:
        def get_all(self):
            return loads

    a = ask.answer("¿Cómo ha evolucionado las horas de M&O?", cur, "PTD", Repo())
    rows = a["components"][0]["rows"]
    assert [r["label"] for r in rows][0] == "2026-09-15" and len(rows) == 5
    last = rows[-1]["values"]
    summary = views.summary(cur, "PTD")["categories"]["M&O"]
    assert last["Horas M&O"]["value"] == pytest.approx(summary["hours"]) and last["% de las SAH"]["value"] == pytest.approx(summary["pct"])
    assert last["% de las SAH"]["value"] == pytest.approx(0.004, abs=0.0006)
