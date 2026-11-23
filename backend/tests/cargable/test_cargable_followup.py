"""Repreguntas: heredar el contexto, decirlo, y negarse en claro cuando no lo hay.

El fallo que esto protege es el peor de todos: antes, «solo España» después de preguntar por una unidad contestaba con
el ranking de países de TODA Iberia, sin avisar de que había perdido el hilo. En una reunión eso lleva a una conclusión
equivocada con aplomo. La regla que se protege aquí es: **o lo hereda, o lo dice; nunca contesta otra cosa.**
"""

from __future__ import annotations

import pytest

from app.cargable import ask, followup
from app.cargable.repo import StoredLoad
from app.cargable.understand import Scope


def _ask(q: str, load: StoredLoad, repo=None, **kw) -> dict:
    return ask.answer(q, load, "PTD", repo, **kw)


def _tables(res: dict) -> list[dict]:
    return [c for c in res["components"] if c["type"] == "table"]


# ------------------------------------------------------------------ qué cuenta como repregunta
@pytest.mark.parametrize(
    "q",
    ["solo España", "sólo Portugal", "y por país", "ahora por nivel", "dentro de eso", "de esos, ¿cuál va peor?",
     "y en ese nivel", "la segunda unidad", "también por industria"],
)
def test_these_are_follow_ups(q: str) -> None:
    assert followup.is_followup(q)


@pytest.mark.parametrize(
    "q",
    ["¿Cómo vamos?", "¿Qué servicios van peor frente al objetivo?", "¿Y qué alertas hay?",
     "¿Dónde tengo los problemas de Digital Core?", "¿Cómo ha evolucionado la chargeability por corte?"],
)
def test_these_are_not_follow_ups(q: str) -> None:
    """Una pregunta completa nunca debe tratarse como continuación, o se rompe lo que ya funcionaba."""
    assert not followup.is_followup(q)


def test_narrowing_needs_context_but_adding_a_cut_does_not() -> None:
    """«solo España» estrecha algo anterior; «y por país» solo añade un corte y nombra su propio perímetro."""
    assert followup.needs_context("solo España")
    assert followup.needs_context("dentro de eso")
    assert followup.needs_context("la segunda")
    assert not followup.needs_context("y por país")
    assert not followup.needs_context("ahora por nivel")


# ------------------------------------------------------------------ sin contexto: negarse, no inventar
def test_a_narrowing_without_context_is_refused_by_name(syn: StoredLoad) -> None:
    res = _ask("solo España", syn)
    assert res["outcome"] == "clarify"
    assert _tables(res) == []  # ninguna cifra: lo contrario sería contestar otra cosa
    assert "no tengo ese contexto" in res["answer_md"]
    assert "continuación" in res["understood"]


def test_the_refusal_never_quotes_a_figure(syn: StoredLoad) -> None:
    res = _ask("solo España", syn)
    assert res["components"] == []
    assert res["verified"] is False


def test_an_unsupported_follow_up_says_what_it_cannot_do(syn: StoredLoad) -> None:
    res = _ask("ahora ordénalo por horas", syn, previous={"path": "Digital Core"})
    assert res["outcome"] == "clarify"
    assert "ordenar la tabla" in res["answer_md"]
    assert _tables(res) == []


def test_adding_a_cut_without_context_still_answers_about_iberia(syn: StoredLoad) -> None:
    """Esto ya funcionaba y se ofrece como sugerencia: no debe empezar a rechazarse."""
    res = _ask("¿Y por país?", syn)
    assert res["outcome"] == "verified"
    assert _tables(res)


# ------------------------------------------------------------------ con contexto: heredar y decirlo
def test_a_narrowing_inherits_the_previous_scope(syn: StoredLoad) -> None:
    # el nodo del fixture sintético se llama "A": no se puede nombrar en una frase (el parser ignora nombres de una
    # letra), así que el ámbito anterior se pasa tal cual, que es justo lo que hace el portal
    unit, country = _a_unit(syn), _a_country(syn)
    second = _ask("solo " + country, syn, previous={"path": unit})
    assert second["outcome"] == "verified"
    assert second["context_used"]["path"] == unit
    assert second["context_used"]["country"] == country
    assert _tables(second)


def test_inheriting_is_never_silent(syn: StoredLoad) -> None:
    """Heredar sin decirlo sería el mismo pecado que responder otra cosa sin decirlo."""
    res = _ask("solo " + _a_country(syn), syn, previous={"path": _a_unit(syn)})
    assert "heredando" in res["understood"]
    assert res["assumptions"]
    assert _a_unit(syn) in res["assumptions"][0]


def test_a_question_naming_a_slice_overrides_the_inherited_one(syn: StoredLoad) -> None:
    """Si la repregunta nombra un país, manda ese, no el heredado."""
    country = _a_country(syn)
    res = _ask("y " + country, syn, previous={"path": _a_unit(syn), "country": "Narnia"})
    assert res["context_used"]["country"] == country


def test_the_screen_perimeter_answers_a_question_that_names_nothing(syn: StoredLoad) -> None:
    """Preguntar desde Foco: «¿dónde tengo los problemas?» sin nombrar nada usa los filtros de pantalla."""
    res = _ask("¿Dónde tengo los problemas?", syn, context={"path": _a_unit(syn)})
    assert res["outcome"] == "verified"
    assert res["context_used"]["path"] == _a_unit(syn)
    assert "los filtros de la pantalla" in res["understood"]


def test_the_thread_beats_the_screen(syn: StoredLoad) -> None:
    res = _ask("¿Dónde tengo los problemas?", syn, context={"path": "No existe"}, previous={"path": _a_unit(syn)})
    assert res["context_used"]["path"] == _a_unit(syn)
    assert "la pregunta anterior" in res["understood"]


def test_a_refusal_keeps_the_thread_alive(syn: StoredLoad) -> None:
    """Tras un «no sé hacer eso», el contexto no se pierde: la siguiente repregunta sigue funcionando."""
    res = _ask("ahora ordénalo por horas", syn, previous={"path": _a_unit(syn)})
    assert res["context_used"]["path"] == _a_unit(syn)


# ------------------------------------------------------------------ el contexto que viaja
def test_every_answer_with_figures_leaves_a_scope(syn: StoredLoad) -> None:
    for q in ("¿Cómo vamos?", "¿Qué servicios van peor frente al objetivo?", "¿Y por país?"):
        res = _ask(q, syn)
        assert res["context_used"] is not None, q


def test_a_refusal_without_context_invents_none(syn: StoredLoad) -> None:
    assert _ask("solo España", syn)["context_used"] is None


def test_an_empty_scope_is_not_a_scope() -> None:
    """«Iberia entera» y «no tengo contexto» no se pueden confundir: la primera responde, la segunda pregunta."""
    assert Scope.from_dict(None) is None
    assert Scope.from_dict({}) is None
    assert Scope.from_dict({"path": "", "country": None}) is None
    assert Scope.from_dict({"path": "Digital Core"}) is not None


def test_unknown_keys_in_the_context_are_ignored() -> None:
    scope = Scope.from_dict({"path": "X", "cliente": "ACME", "dim": "level"})
    assert scope is not None and scope.path == "X"
    assert not hasattr(scope, "cliente")


# ------------------------------------------------------------------ el objetivo oficial no se hereda
def test_an_inherited_filter_drops_the_official_target(syn: StoredLoad) -> None:
    """Heredar un país no puede convertir el objetivo oficial de un servicio en el de un recorte (spec §2.3)."""
    from app.cargable import explain
    from app.cargable.understand import Scope as S

    unit = _a_unit(syn)
    assert explain._kind(S(path=unit)) == "l3"  # el servicio entero sí tiene objetivo oficial
    assert explain._kind(S(path=unit, country=_a_country(syn))) == "none"  # el recorte, no
    assert explain._kind(S(path=unit, mgmt_level="Manager")) == "none"
    assert explain._kind(S()) == "total"  # Iberia sin filtros sigue siendo el objetivo oficial

    narrowed = _ask("solo " + _a_country(syn), syn, previous={"path": unit})
    assert narrowed["outcome"] == "verified"
    assert "estimado" in narrowed["answer_md"]


# ------------------------------------------------------------------ ayudas
def _a_unit(load: StoredLoad) -> str:
    from app.cargable import views

    return views.by_service(load, "PTD")["rows"][0]["label"]


def _a_country(load: StoredLoad) -> str:
    return str(load.fact["country"].dropna().iloc[0])


@pytest.mark.data
def test_the_meeting_thread_on_the_real_cut(real_stored: StoredLoad) -> None:
    """El guion real: unidad -> solo España -> y por industria, sin repetir el perímetro."""
    t1 = _ask("Dame el cargable de Digital Core por nivel de gestión", real_stored)
    assert t1["context_used"]["path"] == "Digital Core"
    assert t1["context_used"]["dim"] == "level"

    t2 = _ask("solo España", real_stored, previous=t1["context_used"])
    assert t2["outcome"] == "verified"
    assert t2["context_used"]["path"] == "Digital Core"
    assert t2["context_used"]["country"] == "Spain"
    assert t2["context_used"]["dim"] == "level"  # el corte por nivel se mantiene
    assert "heredando" in t2["understood"]

    t3 = _ask("y por industria", real_stored, previous=t2["context_used"])
    assert t3["context_used"]["dim"] == "industry"
    assert t3["context_used"]["country"] == "Spain"  # el país se conserva


@pytest.mark.data
def test_the_old_failure_is_gone(real_stored: StoredLoad) -> None:
    """Sin contexto, «solo España» YA NO contesta el ranking de países de toda Iberia."""
    res = _ask("solo España", real_stored)
    assert res["outcome"] == "clarify"
    assert _tables(res) == []
    assert "Portugal" not in res["answer_md"]
