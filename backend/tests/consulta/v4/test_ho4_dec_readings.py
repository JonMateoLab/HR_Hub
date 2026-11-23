"""controller 2026-11-05 (ISSUE-122..124): three readings are decided, and the answer states the one it took.
- «cartera» = the Responsable block («mi cartera», «la cartera JC»); «portfolio» stays the Portfolio field.
- «% del plan» = attainment (real / plan), worded «cumplimiento».
- «cci» alone = CCI% (the margin); «contract ci» = Contract CI in k$."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s


def _t(tools, q):
    lex = make_engine(data_access(tools)).lexicon()
    return resolve(normalize(q, lex), lex)


# ---------------------------------------------------------------- cartera / portfolio
@pytest.mark.parametrize("q", ["Revenue por cartera", "Revenue de mi cartera", "¿qué cartera tiene más Revenue?", "Revenue de las carteras"])
def test_cartera_is_the_responsable_block_never_the_portfolio_field(tools, q):
    t = _t(tools, q)
    ms = [m for m in t.mentions if m.type == "set" and not m.weak]
    assert ms and ms[0].first.binding.name == "responsable_block"
    assert not any(r.binding.dim == "Portfolio" for m in t.mentions for r in m.candidates), [
        (m.text, [(r.type, r.binding) for r in m.candidates]) for m in t.mentions
    ]


@pytest.mark.parametrize("q", ["Revenue por portfolio", "Revenue por portafolio"])
def test_portfolio_stays_the_portfolio_field(tools, q):
    t = _t(tools, q)
    ax = [m for m in t.mentions if m.type == "axis"]
    assert ax and ax[0].first.binding.dim == "Portfolio", [(m.text, m.type, m.first.binding) for m in t.mentions]


def test_the_answer_says_cartera_is_the_responsable_block(tools):
    eng = make_engine(data_access(tools))
    plan = q1(s("composicion", measures=[REV], group_by=[{"kind": "set", "name": "responsable_block"}]))
    r = ask(eng, "Revenue por cartera", plan)
    assert not r.error, r.error
    assert "bloque de Responsable" in " ".join(r.meta["assumptions"]) and "portfolio" in " ".join(r.meta["assumptions"]).lower()


# ---------------------------------------------------------------- % del plan
@pytest.mark.parametrize("q", ["¿qué % del plan llevamos de Revenue?", "Revenue, % del plan", "Revenue % del plan alcanzado"])
def test_pct_of_plan_is_attainment_and_says_cumplimiento(tools, q):
    t = _t(tools, q)
    f = [m for m in t.mentions if m.type == "form_cue"]
    assert f and f[0].first.binding.key == "attainment", [(m.text, m.type) for m in t.mentions]
    eng = make_engine(data_access(tools))
    plan = q1(s(measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "attainment"}}]))
    r = ask(eng, q, plan)
    assert not r.error, r.error
    assert "cumplimiento" in " ".join(r.meta["assumptions"]), r.meta["assumptions"]


# ---------------------------------------------------------------- cci / contract ci
@pytest.mark.parametrize("q", ["cuánto cci tiene LS", "dime el cci", "el cci de LS"])
def test_cci_alone_is_the_margin_and_says_so(tools, q):
    t = _t(tools, q)
    m = next(m for m in t.mentions if m.type == "metric")
    assert m.first.binding.key == "CCI%", (m.text, m.first.binding.key)


@pytest.mark.parametrize("q", ["el contract ci de LS", "Contract CI de LS", "¿cuánto es el contract CI?"])
def test_contract_ci_is_the_amount_in_k_usd(tools, q):
    t = _t(tools, q)
    m = next(m for m in t.mentions if m.type == "metric")
    assert m.first.binding.key == "Contract CI"


@pytest.mark.parametrize("q,key", [("dime el cci", "CCI%"), ("dime el contract ci", "Contract CI")])
def test_the_reading_is_declared(tools, q, key):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, q1(s(measures=[{"key": key}])))
    assert not r.error, r.error
    said = " ".join(r.meta["assumptions"])
    if key == "CCI%":
        assert "CCI%" in said and "Contract CI" in said and "margen" in said
    else:
        assert "Contract CI" in said and "k$" in said
