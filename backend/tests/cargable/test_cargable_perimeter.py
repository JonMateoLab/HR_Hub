"""El perimetro compartido (ADR-0050): un solo modelo de "que trozo de Iberia estoy mirando", usado por el Resumen y
por Foco. Lo que se prueba aqui es justamente lo que antes podia divergir, porque estaba escrito dos veces.

El pivote sintetico: un servicio ``A`` con L4 ``X`` (17 FTE) e ``Y`` (2 FTE); solo las dos hojas de Leadership
(1 FTE cada una) llevan pais (Spain, Portugal).
"""

from __future__ import annotations

import pytest

from app.cargable import focus, perimeter, report, views


def _vacio():
    return perimeter.normalize(None)


# ---------- las dos pantallas miran lo mismo
def test_resumen_y_foco_dan_la_misma_cifra_para_el_mismo_perimetro(syn):
    for path, detalles in ((None, {}), ("A", {}), (None, {"country": "Spain"}), ("A", {"country": "Spain"})):
        r = report.report(syn, [syn], "PTD", path, detalles)["headline"]["PTD"]
        f = focus.focus(syn, "PTD", path, "org", detalles)["node"]
        assert r["chg"] == pytest.approx(f["chg"]), (path, detalles)
        assert r["fte"] == pytest.approx(f["fte"]), (path, detalles)
        # y el mismo objetivo, con la misma procedencia: es lo que hacia falta que no se pudiera desincronizar
        assert r["goal_source"] == f["goal_source"] and r["goal"] == pytest.approx(f["goal"]), (path, detalles)


def test_el_perimetro_se_dice_igual_en_las_dos(syn):
    detalles = {"country": "Spain"}
    r = report.report(syn, [syn], "PTD", "A", detalles)
    f = focus.focus(syn, "PTD", "A", "org", detalles)
    assert r["filters"]["chips"] == f["filters"]
    assert r["label"] == "A · Spain"


# ---------- el objetivo oficial no se hereda
def test_cualquier_detalle_apaga_el_objetivo_oficial(syn):
    assert perimeter.scope_for("", _vacio()) == "total"
    assert perimeter.scope_for("A", _vacio()) == "l3"
    assert perimeter.scope_for("A > X", _vacio()) == "none"  # por debajo del servicio no hay objetivo oficial
    assert perimeter.scope_for("A", {**_vacio(), "country": "Spain"}) == "none"


# ---------- las unidades que no se publican
def test_una_unidad_oculta_no_se_alcanza_escribiendo_su_ruta(syn, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - A\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    # Antes de ADR-0050 esto lo comprobaba el Resumen y Foco no: `?path=A` entraba y la pantalla la ensenaba entera.
    for llamada in (
        lambda: report.report(syn, [syn], "PTD", "A"),
        lambda: focus.focus(syn, "PTD", "A"),
        lambda: perimeter.apply(syn.fact, "A", _vacio()),
    ):
        with pytest.raises(views.UnknownNode) as e:
            llamada()
        assert "A" not in str(e.value)  # ni siquiera el error la nombra: oculta e inexistente se dicen igual


def test_una_oculta_tampoco_se_ofrece_ni_se_lista(syn, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - A\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    assert perimeter.options(syn, "PTD", None, _vacio())["l3"] == []
    assert report.report(syn, [syn], "PTD")["main"]["rows"] == []


# ---------- lo que se puede seguir eligiendo
def test_cada_dimension_se_calcula_sin_su_propio_filtro(syn):
    con_spain = perimeter.options(syn, "PTD", None, {**_vacio(), "country": "Spain"})
    # Con Espana puesto, el selector de pais sigue ofreciendo Portugal: si no, no habria desde donde cambiarlo.
    assert "Portugal" in con_spain["country"]


def test_la_tabla_de_una_dimension_ignora_su_propio_filtro(syn):
    r = report.report(syn, [syn], "PTD", None, {"country": "Spain"})
    etiquetas = [x["label"] for x in r["countries"]["rows"]]
    assert "Portugal" in etiquetas and r["countries"]["ignores"] == "country"
    # la de niveles, en cambio, no lleva filtro de nivel puesto, asi que no ignora nada
    assert r["levels"]["ignores"] is None


# ---------- el camino del arbol
def test_el_perimetro_acumula_y_cada_pieza_se_puede_quitar(syn):
    chips = perimeter.chips("A > X", {**_vacio(), "country": "Spain"})
    assert [(c["key"], c["value"], c["remove_to"]) for c in chips] == [
        ("path", "A", ""),
        ("path", "X", "A"),
        ("country", "Spain", None),
    ]
    assert perimeter.label("A > X", {**_vacio(), "country": "Spain"}) == "A · X · Spain"
    assert perimeter.label("", _vacio()) == "Iberia"
