"""The structured answers (problems, why, where it rose, a cut by one dimension) on the synthetic pivot, whose only service ``A``
is renamed «Alfa» here (a one-letter name is too short to be recognised in a sentence)."""

from __future__ import annotations

import dataclasses

import pytest

from app.cargable import ask, views


def alfa(load):
    fact = load.fact.assign(l3="Alfa", node_path=load.fact["node_path"].str.replace(r"^A", "Alfa", regex=True))
    return dataclasses.replace(load, fact=fact, goals=load.goals.assign(l3=load.goals["l3"].replace({"A": "Alfa"})))


class Repo:
    def __init__(self, previous=None):
        self.previous, self.root = previous, "t"

    def get_previous(self, load_id):
        return self.previous

    def previous_load_id(self, load_id):
        return self.previous.load_id if self.previous else None

    def get_all(self):
        """Los cortes que este doble conoce. Con menos de tres no hay ruido que medir, así que las alertas no lo llevan."""
        return [self.previous] if self.previous else []


def table(a, i=0):
    return [c for c in a["components"] if c["type"] == "table"][i]


def labels(t):
    return [r["label"] for r in t["rows"]]


def test_problems_lists_the_units_below_the_service_and_answers_yes_or_no(syn):
    a = ask.answer("¿Tengo algún problema en Alfa?", alfa(syn), "PTD", Repo())
    assert a["verified"] and set(labels(table(a))) == {"X", "Y"}
    assert a["answer_md"].startswith(("Sí. ", "No. ")) and "Alfa" in a["answer_md"]
    # only rows with 10 FTE or more count as a problem: X has 17, Y has 2
    x = next(r for r in table(a)["rows"] if r["label"] == "X")["values"]["vs objetivo"]["value"]
    assert a["answer_md"].startswith("Sí. " if x is not None and x < 0 else "No. ")


def test_the_table_of_problems_goes_from_the_biggest_money_loss_to_the_smallest(syn):
    t = table(ask.answer("¿Dónde tengo los problemas en Alfa?", alfa(syn), "PTD", Repo()))
    impact = [r["values"]["Impacto"]["value"] for r in t["rows"] if r["values"]["Impacto"]["value"] is not None]
    assert impact == sorted(impact)


def test_a_dimension_cuts_the_slice_and_adds_up(syn):
    a = ask.answer("¿Me puedes pasar el cargable de Alfa por país?", alfa(syn), "PTD", Repo())
    t = table(a)
    assert set(labels(t)) == {"Spain", "Portugal", views.NO_DATA} and t["title"] == "Alfa por país"
    assert sum(r["values"]["FTE"]["value"] for r in t["rows"]) == pytest.approx(19)  # every person is in some row
    fte = [r["values"]["FTE"]["value"] for r in t["rows"]]
    assert fte == sorted(fte, reverse=True)  # biggest first


def test_a_country_is_a_slice_too(syn):
    a = ask.answer("¿Dónde tengo los problemas por nivel de gestión en Spain?", alfa(syn), "PTD", Repo())
    assert a["verified"] and "Spain" in a["understood"] and table(a)["title"].startswith("Management Level Group")


def test_where_it_rose_compares_with_the_previous_cut(syn_two_cuts):
    new, old = alfa(syn_two_cuts.get()), alfa(syn_two_cuts.get(as_of="2026-10-31"))
    a = ask.answer("¿Dónde se ha incrementado el cargable de Alfa?", new, "PTD", Repo(old))
    t = table(a)
    assert t["columns"] == ["Chargeability", "Corte anterior", "Cambio", "FTE"] and "2026-10-31" in t["title"]
    assert "frente a" in a["answer_md"] and "corte anterior" in a["answer_md"]
    delta = [r["values"]["Cambio"]["value"] for r in t["rows"]]
    assert delta == sorted(delta, reverse=True)  # the biggest rise first
    assert all(r["values"]["Corte anterior"]["value"] is not None for r in t["rows"])


def test_without_a_previous_cut_it_says_so_instead_of_inventing_a_change(syn):
    a = ask.answer("¿Dónde se ha incrementado el cargable de Alfa?", alfa(syn), "PTD", Repo(None))
    assert a["outcome"] == "clarify" and "No hay un corte anterior" in a["answer_md"] and a["components"] == []


def test_why_gives_where_the_hours_are_lost_and_the_non_chargeable_time(syn):
    a = ask.answer("¿Por qué está tan bajo el cargable de Alfa?", alfa(syn), "PTD", Repo())
    assert a["verified"] and "Alfa" in a["answer_md"] and "Iberia está en" in a["answer_md"]
    first = table(a, 0)
    assert first["title"].endswith("por horas por debajo del objetivo")


def test_why_says_so_when_the_slice_is_not_low(syn):
    fact = syn.fact.assign(chg_hrs=syn.fact["std_hrs"])  # 100 % chargeable: far above any goal
    a = ask.answer("¿Por qué está tan bajo el cargable de Alfa?", alfa(dataclasses.replace(syn, fact=fact)), "PTD", Repo())
    assert a["answer_md"].startswith("En realidad Alfa no está por debajo")


def test_a_question_it_cannot_place_still_reaches_the_keyword_intents(syn):
    a = ask.answer("¿Qué servicios van peor frente al objetivo?", alfa(syn), "PTD", Repo())
    assert table(a)["title"] == "Por servicio"  # the old answer, untouched
