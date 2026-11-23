"""Gate fix round 1, unit lane: harness record (F1), renderer (F6), completion rules, prompt and library."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.agents.consulta.v4.answer.render import _kpi
from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.bind import complete_valor_measures
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Vs
from app.agents.consulta.v4.translate.examples import default_library
from app.agents.consulta.v4.translate.prompt import PROMPT_VERSION, RULES, build_system_prompt
from evals.consulta.gate import runner

CAT = load_catalog()


@pytest.mark.parametrize("tid", ["S173", "S175", "S178", "S179"])
def test_f1_the_gate_record_carries_charts_n(tid):
    chart = {"id": "c1", "type": "chart"}
    r = runner.to_record(SimpleNamespace(answer_md="x", verified=True, components=[chart, {"type": "kpi"}],
                                         meta={}, error=None))  # fmt: skip
    assert (r["charts_n"], r["components_n"], r["tool_calls_n"]) == (1, 2, 0), tid
    # an engine that reports `charts` itself wins, and an INFRA record counts none
    assert (
        runner.to_record(
            SimpleNamespace(answer_md="x", verified=True, components=[], charts=[chart], meta={})
        )["charts_n"]
        == 1
    )
    assert runner._infra_record("boom")["charts_n"] == 0


def test_s032_render_kpi_survives_a_plan_with_no_abs_fact():
    facts = {
        "f1": {"value": 1.0, "unit": "k$", "display": "1,00 k$"},
        "f2": {"value": -0.19, "unit": "%", "display": "-19,20 %"},
    }
    out = _kpi("k1", "t", {"value": "f1", "vs_plan": {"abs": None, "pct": "f2"}}, facts, {"tool": "x"})
    assert out["vs_plan"]["abs"] is None and out["vs_plan"]["pct"]["display"] == "-19,20 %"
    out = _kpi("k1", "t", {"value": "f1", "vs_plan": {"abs": "gone", "pct": None}}, facts, {"tool": "x"})
    assert out["vs_plan"] == {"abs": None, "pct": None}


def _forms(ms):
    return [(m.vs.base, m.vs.form) if m.vs else None for m in ms]


def test_completion_orders_level_abs_pct_and_keeps_other_measures():
    ms = (MeasureSpec(key="B2B"), MeasureSpec(key="Revenue", vs=Vs(base="plan", form="pct")))
    out = complete_valor_measures(ms, CAT, attainment_ok=False)
    assert [(m.key, f) for m, f in zip(out, _forms(out), strict=True)] == [
        ("B2B", None), ("Revenue", None), ("Revenue", ("plan", "abs")), ("Revenue", ("plan", "pct")),
    ]  # fmt: skip


def test_attainment_only_when_asked():
    ms = (MeasureSpec(key="Revenue", vs=Vs(base="plan", form="attainment")),)
    assert _forms(complete_valor_measures(ms, CAT, attainment_ok=True)) == [None, ("plan", "attainment")]
    assert ("plan", "attainment") not in _forms(complete_valor_measures(ms, CAT, attainment_ok=False))


def test_completion_never_exceeds_six_measures():
    ms = tuple(
        MeasureSpec(key=k, vs=Vs(base="plan", form="pct")) for k in ("Revenue", "Sales", "Missing Revenues")
    )
    assert len(complete_valor_measures(ms, CAT, attainment_ok=False)) <= 6


def test_prompt_carries_the_rules_that_the_gate_run_failed_on():
    assert int(PROMPT_VERSION.removeprefix("t")) >= 5  # the rules below stay; later streams bump the version
    for needle in ("vs plan %", "QV-29", "population", "Master Client Level 1 Name", "unknown_term", "claim"):
        assert needle in RULES
    sysp = build_system_prompt(CAT)
    assert "ES «cliente»" in sysp and "NO es «cliente»" in sysp


def test_library_has_a_validated_example_per_f11_capability():
    caps = {e.capability for e in default_library().examples}
    assert {"multipaso_show", "conteo_condicion", "conteo_condicion_compuesta", "ranking_cliente",
            "valor_vs_plan_pct", "valor_cumplimiento", "sin_fuente_termino", "afirmacion_del_usuario"} <= caps  # fmt: skip


def test_claim_caveat_quotes_the_engine_and_stays_silent_when_the_claim_agrees():
    from app.agents.consulta.v4.qpl.bind import BoundClaim
    from app.agents.consulta.v4.verify.claims import claim_caveats

    f = [
        SimpleNamespace(value=-7.27, unit="%", display="-7,27 %"),
        SimpleNamespace(value=-631.5, unit="k$", display="-631,50 k$"),
    ]
    wrong = claim_caveats([BoundClaim(id="n1", value=-16, unit="%", text="-16%")], f)
    assert wrong == ("Tu cifra (-16%) no coincide con la del motor (-7,27 %).",)
    assert claim_caveats([BoundClaim(id="n1", value=-7.27, unit="%", text="-7,27%")], f) == ()
    assert (
        claim_caveats([BoundClaim(id="n1", value=-0.6315, unit="M$", text="-0,63 M$")], f) == ()
    )  # 630 k$ ~ 631,5 only by tol
    assert (
        claim_caveats([BoundClaim(id="n1", value=-40, unit=None, text="-40")], f) == ()
    )  # no unit: nothing to compare


def test_gilc_is_not_rewritten_as_a_vs_plan_form():
    ms = (MeasureSpec(key="Rev GILC%"),)
    assert complete_valor_measures(ms, CAT, attainment_ok=False) == ms
