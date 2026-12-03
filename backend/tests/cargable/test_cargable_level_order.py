"""El escalafón: el Management Level Group y el Management Level se leen por senioridad, no por tamaño.

Lo que protegen estos tests:
* el orden es el mismo en las cuatro pantallas que enseñan niveles (Resumen, Explorar, Foco y las vistas de la API):
  si una lo ordenara por FTE, dos pantallas del portal dirían lo mismo en distinto orden;
* un valor que no esté en el escalafón no se pierde: va al final (el extracto podría traer un grupo nuevo);
* las demás dimensiones siguen saliendo de mayor a menor, que es como se leen (país, industria, unidad);
* el orden no toca ninguna cifra: las mismas filas, con las mismas horas.
"""

from __future__ import annotations

import pytest

from app.cargable import focus, report, views
from app.cargable.ingest import LEVEL_ORDER, MGMT_LEVEL_TOP, value_rank
from app.cargable.repo import StoredLoad

# El sintético trae «Leadership», que NO es un valor real del extracto («Accenture Leadership» sí lo es): sirve para
# comprobar lo que pasa con un grupo desconocido, que es ir al final sin desaparecer.
SYN_EXPECTED = ["Manager", "Analyst", "Leadership"]


def test_the_ladder_is_the_six_real_groups_most_senior_first() -> None:
    assert LEVEL_ORDER == ("Accenture Leadership", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate")
    assert [value_rank("level", v) for v in LEVEL_ORDER] == [0, 1, 2, 3, 4, 5]
    assert value_rank("level", "Accenture Leadership") < value_rank("level", "Associate")


def test_the_management_level_ladder_comes_out_of_the_value_itself() -> None:
    """«11-Analyst» ES el CL 11: el orden sale del dato, no de una tabla a mano. Senior MD y MD van por delante."""
    ladder = ["Senior Managing Director", "Managing Director", "5-Associate Director", "6-Senior Manager", "7-Manager",
              "8-Associate Manager", "9-Team Lead/Consultant", "10-Senior Analyst", "11-Analyst", "12-Associate",
              "13-New Associate"]
    ranks = [value_rank("mgmt_level", v) for v in ladder]
    assert ranks == sorted(ranks), "de mas senior a menos, con los numeros subiendo hacia abajo"
    assert MGMT_LEVEL_TOP[0] == "Senior Managing Director"
    assert sorted(ladder) != ladder, "alfabeticamente «10-» iria antes que «5-»: por eso hace falta el escalafon"
    assert value_rank("mgmt_level", "4-Algo Nuevo") < value_rank("mgmt_level", "5-Associate Director")
    assert value_rank("mgmt_level", "Un Nivel Sin Numero") == 99


def test_an_unknown_value_goes_last_and_is_never_dropped() -> None:
    assert value_rank("level", "Grupo Nuevo") > value_rank("level", LEVEL_ORDER[-1])
    assert value_rank("level", views.NO_DATA) > value_rank("level", LEVEL_ORDER[-1])
    assert value_rank("country", "Spain") == 0, "una dimensión sin escalafón no ordena por valor"


@pytest.mark.parametrize("period", ["PTD", "QTD"])
def test_level_view_reads_as_a_ladder_not_as_a_ranking(syn: StoredLoad, period: str) -> None:
    """Analyst tiene MÁS gente que Manager en el sintético: si el orden fuera por tamaño, iría primero."""
    rows = views.by_level(syn, period)["rows"]
    assert [r["label"] for r in rows] == SYN_EXPECTED
    assert rows[1]["fte"] > rows[0]["fte"], "el test no diría nada si el escalafón coincidiera con el tamaño"


def test_focus_breakdown_by_level_uses_the_same_order(syn: StoredLoad) -> None:
    v = focus.focus(syn, "PTD", by="level")
    assert [r["label"] for r in v["rows"]] == SYN_EXPECTED
    assert v["by_label"] == "Management Level Group"


def test_the_report_level_table_uses_the_same_order(syn: StoredLoad) -> None:
    r = report.report(syn, [syn], "PTD")
    assert [x["label"] for x in r["levels"]["rows"]] == SYN_EXPECTED
    assert r["levels"]["title"] == "Management Level Group"


def test_other_dimensions_still_come_biggest_first(syn: StoredLoad) -> None:
    for dim in ("country", "industry"):
        rows = views.by_dimension(syn, "PTD", dim)["rows"]
        assert [r["fte"] for r in rows] == sorted((r["fte"] for r in rows), reverse=True), dim
    children = views.tree(syn, "PTD")["children"]
    assert [c["fte"] for c in children] == sorted((c["fte"] for c in children), reverse=True)


def test_the_order_does_not_change_any_figure(syn: StoredLoad) -> None:
    """Ordenar es ordenar: las mismas filas y las mismas horas que antes, solo que en otro orden."""
    rows = views.by_level(syn, "PTD")["rows"]
    node = views.by_level(syn, "PTD")["total"]
    assert sum(r["std_hrs"] for r in rows) == pytest.approx(node["std_hrs"])
    assert sum(r["chg_hrs"] for r in rows) == pytest.approx(node["chg_hrs"])
