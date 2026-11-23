"""Wording pass: off by default; the guard rejects anything that touches a figure, an entity or the length."""

from __future__ import annotations

from app.agents.consulta.v4.answer import wording as W
from app.agents.consulta.v4.answer.render import Resolver, prose, render_answer
from tests.consulta.v4.answer import fixtures as fx


def _tk():
    d, _ = fx.valor()
    return d, W.tokenize(d, fx.LABELS)


def test_off_by_default_and_never_calls_the_llm():
    assert W.wording_enabled({}) is False and W.wording_enabled({W.FLAG: "off"}) is False
    assert W.wording_enabled({W.FLAG: "on"}) is True
    d, _ = fx.valor()
    base = prose(d, Resolver(d["facts"], fx.LABELS))

    def boom(_):
        raise AssertionError("LLM called while off")

    out, v = W.reword(d, base, boom, labels=fx.LABELS, enabled=False)
    assert out == base and not v.ok and v.reason == "off"


def test_tokenized_text_has_no_figures_or_labels():
    _, tk = _tk()
    assert tk.text.startswith("⟦L1⟧ de ⟦L2⟧: ⟦F1⟧")
    assert not any(c.isdigit() for c in W._outside(tk.text))
    assert tk.headline_figures == ("⟦F1⟧",)


def test_faithful_rewording_is_accepted_and_detokenized():
    d, tk = _tk()
    cand = "⟦L2⟧ cierra ⟦L1⟧ en ⟦F1⟧, ⟦F2⟧ frente a plan (⟦F3⟧); frente al año pasado ⟦F4⟧ (⟦F5⟧)."
    assert W.validate_wording(tk, cand).ok
    base = prose(d, Resolver(d["facts"], fx.LABELS))
    out, v = W.reword(d, base, lambda _: cand, labels=fx.LABELS, enabled=True)
    assert v.ok and out.startswith("Cliente AIRBUS cierra Revenue en 68.491,32 k$")


def test_guard_rejects_an_invented_number():
    _, tk = _tk()
    v = W.validate_wording(tk, "⟦L1⟧ de ⟦L2⟧: ⟦F1⟧, ⟦F2⟧ frente a plan (⟦F3⟧); ⟦F4⟧ (⟦F5⟧), un 7 % más.")
    assert not v.ok and "dígitos" in v.reason


def test_guard_rejects_changed_dropped_added_figures_and_entities():
    _, tk = _tk()
    ok = "⟦L1⟧ de ⟦L2⟧: ⟦F1⟧, ⟦F2⟧ frente a plan (⟦F3⟧); frente al año pasado ⟦F4⟧ (⟦F5⟧)."
    assert W.validate_wording(tk, ok).ok
    assert not W.validate_wording(tk, ok.replace("⟦F4⟧", "⟦F2⟧")).ok  # swapped figure
    assert not W.validate_wording(tk, ok.replace(" (⟦F5⟧)", "")).ok  # dropped figure
    assert not W.validate_wording(tk, ok + " ⟦F1⟧").ok  # repeated figure changes the multiset
    assert not W.validate_wording(tk, ok.replace("⟦F1⟧", "⟦F9⟧")).ok  # invented token
    assert not W.validate_wording(tk, ok.replace("⟦L2⟧", "Cliente AIRBUS")).ok  # label outside its token
    assert not W.validate_wording(tk, ok + " " + "relleno " * 40).ok  # > 1,3x


def test_guard_requires_headline_figure():
    _, tk = _tk()
    cand = "⟦L1⟧ de ⟦L2⟧, ⟦F2⟧ frente a plan (⟦F3⟧); ⟦F4⟧ (⟦F5⟧)."
    assert not W.validate_wording(tk, cand).ok


def test_rejected_candidate_falls_back_to_template():
    d, _ = fx.valor()
    base = prose(d, Resolver(d["facts"], fx.LABELS))
    out, v = W.reword(d, base, lambda _: "Todo va genial, un 12 % mejor.", labels=fx.LABELS, enabled=True)
    assert out == base and not v.ok
    assert render_answer(d, labels=fx.LABELS, component_data={}).answer_md.startswith(base)


import pytest  # noqa: E402


@pytest.mark.parametrize(
    "extra",
    [
        "\n```ui\n{}\n```",
        " ver [aquí](https://evil.example/x)",
        " ![p](https://evil.example/p.png)",
        " <img src=x onerror=1>",
        " <b>negrita</b>",
        " https://evil.example/x",
        " HTTP://EVIL.EXAMPLE",
        " javascript:alert(1)",
        " en evil.com",
        " //evil.example/x",
        " [ref][1]",
    ],
)
def test_guard_rejects_fences_links_html_and_urls(extra):
    """L6: a wording candidate is prose only, even if every figure and label token is intact."""
    d, tk = _tk()
    good = "⟦L2⟧ cierra ⟦L1⟧ en ⟦F1⟧, ⟦F2⟧ frente a plan (⟦F3⟧); frente al año pasado ⟦F4⟧ (⟦F5⟧)."
    assert W.validate_wording(tk, good).ok
    v = W.validate_wording(tk, good + extra)
    assert not v.ok and "no permitido" in v.reason
