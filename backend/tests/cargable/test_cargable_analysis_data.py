"""El análisis entre cortes sobre los cinco cortes reales (15/09 → 15/11/2026). Se salta si faltan los Excel.

Fija las cifras que sostienen la pantalla de Análisis, porque son el argumento de que la pantalla hace falta:
* **Digital Core parece sano** en agregado (+0,1 pp con 4.331 FTE) y por dentro esconde miles de horas;
* **AI and Data lleva los cinco cortes por debajo** y acumula −4.508 h: lo crónico no se ve en una foto;
* la subida de Iberia del 31/10 al 15/11 (+0,83 pp) es casi toda **tasa**, no mix, y los tres términos cuadran;
* el **déficit bruto** de los servicios por debajo casi dobla al neto que se publica.
"""

from __future__ import annotations

import pytest

from app.cargable import analysis, focus, views

pytestmark = pytest.mark.data

CUT = "2026-11-15"


def _rows(out: dict, path: str) -> dict:
    return next(r for r in out["rows"] if r["path"] == path)


def test_by_node_matches_views_on_every_service(real_stored) -> None:
    """La pantalla nueva no puede discrepar de las anteriores: mismo nodo, misma cifra y mismo objetivo."""
    agg = analysis.by_node(real_stored, "PTD").set_index("node_path")
    for row in views.by_service(real_stored, "PTD")["rows"]:
        node = agg.loc[row["label"]]
        assert float(node["chg"]) == pytest.approx(row["chg"], rel=1e-12), row["label"]
        assert float(node["goal"]) == pytest.approx(row["goal"], rel=1e-12), row["label"]
        assert str(node["goal_source"]) == row["goal_source"] == "official"


def test_ai_and_data_has_been_below_target_in_every_cut(real_cuts_repo) -> None:
    ch = analysis.chronicity(real_cuts_repo.get_all(), "PTD")
    row = _rows(ch, "Digital Core > AI and Data")
    assert row["cuts_present"] == 5
    assert row["cuts_below"] == 5 and row["chronic"] is True
    assert row["deficit_hrs"] == pytest.approx(-4508, abs=1)  # la cifra que ya publica Mi panel para el corte del 15/11
    assert row["trend"]["label"] == "empeora"
    assert all(p["var_pp"] is not None and p["var_pp"] < -1.0 for p in row["series"])


def test_chronicity_distinguishes_improving_from_worsening(real_cuts_repo) -> None:
    ch = analysis.chronicity(real_cuts_repo.get_all(), "PTD")
    assert ch["summary"]["chronic"] >= 10, "en los datos reales hay una cola larga de problemas crónicos"
    assert ch["summary"]["improving"] > 0 and ch["summary"]["worsening"] > 0
    # Reinvented Finance Core: cinco cortes por debajo, pero recuperándose desde −33 pp
    row = _rows(ch, "Finance > Reinvented Finance Core")
    assert row["chronic"] is True and row["trend"]["label"] == "mejora"
    assert row["worst_pp"] < -30.0


def test_the_november_rise_is_rate_not_mix(real_cuts_repo) -> None:
    m = analysis.mix_vs_rate(real_cuts_repo.get_all(), "PTD")
    assert (m["prev_as_of"], m["as_of"]) == ("2026-10-31", CUT)
    assert m["change_pp"] == pytest.approx(0.83, abs=0.02)
    assert m["rate_pp"] == pytest.approx(0.76, abs=0.02)
    assert m["mix_pp"] == pytest.approx(0.06, abs=0.02)
    assert m["driver"] == "tasa"
    # la identidad es exacta: lo que no cuadra se declara, no se reparte
    assert m["rate_pp"] + m["mix_pp"] + m["residual_pp"] == pytest.approx(m["change_pp"], abs=1e-9)
    assert abs(m["residual_pp"]) < 0.01


def test_song_loses_weight_and_that_alone_costs_half_a_point(real_cuts_repo) -> None:
    """El caso que justifica partir la cifra: Song MEJORA su cargable y aun así resta, porque pesa menos."""
    m = analysis.mix_vs_rate(real_cuts_repo.get_all(), "PTD")
    song = next(r for r in m["rows"] if r["label"] == "Song")
    assert song["chg_change_pp"] > 0, "su propio cargable sube"
    assert song["weight_change_pp"] < 0, "pero pierde peso"
    assert song["mix_pp"] == pytest.approx(-0.51, abs=0.02)
    assert song["total_pp"] < 0


def test_digital_core_looks_fine_and_hides_thousands_of_hours(real_stored) -> None:
    ml = analysis.misleading(real_stored, "PTD")
    dc = _rows(ml, "Digital Core")
    assert dc["looks_fine"] is True and dc["var_pp"] == pytest.approx(0.1, abs=0.1)
    assert dc["fte"] == pytest.approx(4331, abs=1)
    assert dc["hidden_hrs"] < -4000
    assert dc["worst_child"]["label"] == "AI and Data"
    assert ml["rows"][0]["path"] == "Digital Core", "es el que más esconde de todos"


def test_priorities_put_the_chronic_and_large_first(real_cuts_repo) -> None:
    pr = analysis.priorities(real_cuts_repo.get_all(), "PTD")
    first = pr["rows"][0]
    assert first["path"] == "Digital Core > AI and Data"
    assert first["chronic"] is True
    assert first["category"]["category"] == "S&U", "su exceso frente a Iberia es banquillo"
    assert first["bench_fte"] is not None and first["bench_fte"] > 50
    assert pr["rows"] == sorted(pr["rows"], key=lambda r: r["persistent_hrs"])


def test_noise_tells_a_volatile_unit_from_a_steady_one(real_cuts_repo) -> None:
    v = analysis.volatility(real_cuts_repo.get_all(), "PTD")
    assert v["Finance > Reinvented Finance Core"]["sigma_pp"] > 5.0, "38 personas: se mueve varios pp por corte"
    assert v["Digital Core"]["sigma_pp"] < 1.5, "4.331 personas: apenas se mueve"


def test_gross_deficit_is_much_larger_than_the_published_net(real_stored) -> None:
    """A5: el neto dice cómo va Iberia; el bruto dice a cuánta gente hay que ir a ver. No son la misma cifra."""
    v = focus.focus(real_stored, "PTD")
    s = v["spread"]
    assert s["deficit_hrs"] == pytest.approx(-5637, abs=5)
    assert s["surplus_hrs"] == pytest.approx(1816, abs=5)
    assert s["offset_share"] == pytest.approx(0.32, abs=0.01)
    assert s["rows_below"] == 5 and s["rows_above"] == 5


def test_where_the_hours_go_differs_by_unit(real_stored) -> None:
    """A1: cada unidad con déficit lo tiene por un motivo distinto, y la referencia de Iberia es lo que lo revela."""
    v = focus.focus(real_stored, "PTD")
    ref = v["reference"]["categories"]
    rows = {r["label"]: r for r in v["rows"]}
    finance = rows["Finance"]["categories"]["S&U"] - ref["S&U"]
    supply = rows["Supply Chain and Engineering"]["categories"]["PD&R"] - ref["PD&R"]
    assert finance * 100 == pytest.approx(5.3, abs=0.2), "a Finance le sobra banquillo"
    assert supply * 100 == pytest.approx(3.3, abs=0.2), "a Supply Chain le sobra formación y recruiting"
    assert v["reference"]["bench_fte"] == pytest.approx(617, abs=2)
    assert v["reference"]["absence_pct"] == pytest.approx(0.269, abs=0.002)


def test_previous_period_categories_explain_the_move_without_the_previous_cut(real_stored) -> None:
    """A4: las cinco columnas que se ingerían y nadie leía. En Finance el banquillo sube 2,6 pp dentro del propio corte."""
    row = next(r for r in focus.focus(real_stored, "PTD")["rows"] if r["label"] == "Finance")
    assert (row["categories"]["S&U"] - row["prev_categories"]["S&U"]) * 100 == pytest.approx(2.6, abs=0.2)
