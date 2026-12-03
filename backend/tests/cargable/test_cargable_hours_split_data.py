"""El split de horas contra los cinco cortes reales: las cifras que se enseñan en pantalla, fijadas una a una."""

from __future__ import annotations

import pytest

from app.cargable import views
from app.cargable.repo import CargableRepository, StoredLoad
from tests.cargable.conftest import stored

pytestmark = pytest.mark.data


@pytest.fixture()
def cuts(real_cuts) -> list[StoredLoad]:
    return [stored(load) for load in real_cuts]


def test_the_bench_hours_of_iberia_and_where_they_are(real_stored: StoredLoad, cuts: list[StoredLoad]) -> None:
    """15/11, PTD: S&U son 39.373 h, el 6,3 % de las horas disponibles, y 4 de cada 10 están en Digital Core."""
    r = views.hours_split(real_stored, cuts, "PTD", "S&U")
    assert r["node"]["hours"] == pytest.approx(39_373, rel=1e-3)
    assert r["node"]["pct"] == pytest.approx(0.0628, abs=5e-4)
    assert r["node"]["bench_fte"] == pytest.approx(617, rel=1e-2)
    org = {x["label"]: x for x in next(b for b in r["by"] if b["key"] == "org")["rows"]}
    assert org["Digital Core"]["share"] == pytest.approx(0.406, abs=5e-3)
    assert [*org][0] == "Digital Core", "el bloque de unidades va de más horas a menos"


def test_the_highest_bench_rate_is_not_the_biggest_volume(real_stored: StoredLoad, cuts: list[StoredLoad]) -> None:
    """Las dos cifras dicen cosas distintas: «Cross Industries» tiene el 21,8 % de sus horas en banquillo (el peso más
    alto por industria) y solo concentra el 2,1 % de las horas, porque son 64 FTE; el volumen está en Financial
    Services (31,4 % de las horas con un 5,1 % de peso). Ordenar por una u otra cambia a quién se revisa primero."""
    r = views.hours_split(real_stored, cuts, "PTD", "S&U")
    rows = next(b for b in r["by"] if b["key"] == "industry")["rows"]
    top_volume = rows[0]
    worst_rate = max(rows, key=lambda x: x["pct"] or 0)
    assert top_volume["label"] == "Financial Services"
    assert top_volume["share"] == pytest.approx(0.314, abs=5e-3)
    assert top_volume["pct"] == pytest.approx(0.051, abs=5e-3)
    assert worst_rate["label"] == "Cross Industries"
    assert worst_rate["pct"] == pytest.approx(0.218, abs=5e-3)
    assert worst_rate["share"] == pytest.approx(0.021, abs=5e-3)
    assert worst_rate["share"] < top_volume["share"]


def test_the_bench_has_been_coming_down_across_the_five_cuts(real_stored: StoredLoad, cuts: list[StoredLoad]) -> None:
    r = views.hours_split(real_stored, cuts, "PTD", "S&U")
    assert len(r["cuts"]) == len(cuts)
    assert [c["as_of"] for c in r["cuts"]] == sorted(c["as_of"] for c in r["cuts"])
    assert r["cuts"][0]["pct"] == pytest.approx(0.083, abs=5e-3)
    assert r["cuts"][-1]["pct"] == pytest.approx(0.063, abs=5e-3)


@pytest.mark.parametrize("category", ["BD", "MD&I", "M&O", "S&U", "PD&R", "Ausencia"])
def test_every_category_adds_up_on_every_dimension(real_stored: StoredLoad, cuts: list[StoredLoad], category: str) -> None:
    r = views.hours_split(real_stored, cuts, "PTD", category)
    for block in r["by"]:
        assert sum(x["hours"] for x in block["rows"]) == pytest.approx(r["node"]["hours"], rel=1e-6), block["key"]


def test_a_filtered_node_keeps_adding_up(real_stored: StoredLoad, cuts: list[StoredLoad]) -> None:
    r = views.hours_split(real_stored, cuts, "PTD", "PD&R", path="Finance")
    assert r["scope_label"] == "Finance"
    assert r["node"]["hours"] > 0
    for block in r["by"]:
        assert sum(x["hours"] for x in block["rows"]) == pytest.approx(r["node"]["hours"], rel=1e-6), block["key"]


def test_hidden_units_are_never_named(real_stored: StoredLoad, cuts: list[StoredLoad]) -> None:
    hidden = views.hidden_units()
    assert hidden, "el fixture de unidades ocultas debe tener algo que ocultar"
    labels = [x["label"] for b in views.hours_split(real_stored, cuts, "PTD", "S&U")["by"] for x in b["rows"]]
    assert not (set(labels) & set(hidden))


def test_the_split_is_the_same_figure_the_portal_shows(real_stored: StoredLoad, cuts: list[StoredLoad]) -> None:
    summary = views.summary(real_stored, "PTD")["categories"]
    for category, cat in summary.items():
        node = views.hours_split(real_stored, cuts, "PTD", category)["node"]
        assert node["hours"] == pytest.approx(cat["hours"], rel=1e-9), category
        assert node["pct"] == pytest.approx(cat["pct"], rel=1e-9), category


def test_the_api_route_answers_the_same(real_cuts_repo: CargableRepository) -> None:
    from fastapi.testclient import TestClient

    from app.cargable.api import create_app

    client = TestClient(create_app(real_cuts_repo))
    r = client.get("/api/cargable/hours", params={"cat": "S&U", "period": "PTD"})
    assert r.status_code == 200
    assert r.json()["node"]["hours"] == pytest.approx(39_373, rel=1e-3)
    assert client.get("/api/cargable/hours", params={"cat": "Cafe"}).status_code == 400
    assert client.get("/api/cargable/hours", params={"cat": "S&U", "path": "No Existe"}).status_code == 404
