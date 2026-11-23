"""Trait 7 end to end on the synthetic close: the measured chains K10, K11 and K33 (variant, unit and last-year turns).
Currency is never converted: last year lives in k€ (Restated / Prior Year) and is shown there, with a note."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
SALES_PLAN_ABS = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}


def turn(eng, prev, text):
    calls = len(eng.translator.calls)
    r = ask(eng, text, None, state=prev.meta["state_json"])
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["outcome"] in OK and not bad, (text, r.answer_md, bad)
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == calls, text
    return r


def test_k10_percentage_then_last_year_in_its_own_unit(tools):
    eng = make_engine(data_access(tools))
    r = ask(
        eng,
        "Sales de CLIENT-A contra plan, en k$.",
        q1(s(measures=[SALES_PLAN_ABS], perimeter=mention("m2"))),
    )
    r = turn(eng, r, "¿en porcentaje?")
    r = turn(eng, r, "¿y frente al año pasado?")
    assert "frente al año pasado 360,00 k€ (−60,00 k€" in r.answer_md
    assert "sin convertir" in r.answer_md  # said, not silently mixed


def test_k11_margin_chain_ends_with_the_k_euro_basis_of_revenue(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Qué margen tiene LS?", q1(s(measures=[{"key": "CCI%"}], perimeter=mention("m2"))))
    r = turn(eng, r, "¿y contra plan, en puntos?")
    assert "−7,00 pp" in r.answer_md
    r = turn(eng, r, "¿y contra el año pasado?")
    assert "pp" in r.answer_md
    r = turn(eng, r, "¿y el revenue contra el año pasado, en k€?")
    assert (
        r.meta["outcome"] in OK and "Revenue Restated" in r.answer_md and "Revenue Prior Year" in r.answer_md
    )
    assert "k$" not in r.answer_md  # no k$ figure next to the k€ basis
    assert "sin convertir" in r.answer_md


def test_k11_the_guard_no_longer_refuses_last_year_in_k_euros(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = ask(eng, "¿y el revenue contra el año pasado, en k€?", None, state=r.meta["state_json"])
    assert r.meta.get("path") != "guard", r.answer_md


def test_k33_last_year_then_plan_at_client_level(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A.", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = turn(eng, r, "¿Y contra el año pasado?")
    assert "k€" in r.answer_md and "sin convertir" in r.answer_md
    r = turn(eng, r, "¿Y comparado con el plan?")
    assert "frente a plan" in r.answer_md
