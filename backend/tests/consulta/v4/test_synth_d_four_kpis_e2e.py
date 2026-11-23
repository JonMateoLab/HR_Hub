"""Decisión del controller 2026-11-04 (ISSUE-075): «¿cómo va <cliente | cluster | Sub-CG sin lente>?» with no metric named answers
Revenue, Sales, CCI% and Missing Rev with their deviation frente a plan (abs + %, pp for CCI%), the engine's figures, NO
severity label, and the footer «*Sin semáforo: las reglas de alerta son por lente.*». Never «Asumo Revenue». A lens perimeter
keeps the cards with severity."""

from __future__ import annotations

import pytest

from app.analysis.contracts import AggregateRequest
from app.lenses.common import v
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")
FOOTER = "*Sin semáforo: las reglas de alerta son por lente.*"
SEVERITIES = ("OK", "REVISAR", "ALERTA")
METRICS = ["Revenue", "Revenue Plan", "Revenue B/(W) Plan", "Revenue vs Plan %", "Sales", "Sales Plan", "Sales B/(W) Plan",
           "Sales vs Plan %", "CCI%", "CCI% B/(W) Plan", "Missing Revenues"]  # fmt: skip


def kpi_lines(md: str) -> dict[str, str]:
    return {ln.lstrip("- ").split(":")[0]: ln.lstrip("- ") for ln in md.splitlines() if ln.startswith("- ")}


@pytest.mark.parametrize("q", ["¿cómo va CLIENT-A?", "¿cómo va el cliente CLIENT-A?", "¿qué tal va CLIENT-A?"])
def test_a_client_gets_the_four_kpis_with_no_severity_and_the_footer(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer" and not eng.translator.calls, r.answer_md
    assert "Asumo" not in r.answer_md, r.answer_md
    lines = kpi_lines(r.answer_md)
    assert list(lines) == ["Revenue", "Sales", "CCI%", "Missing Rev"], r.answer_md
    assert FOOTER in r.answer_md, r.answer_md
    for ln in lines.values():
        assert not any(sv in ln.replace("Revenue", "").split() for sv in SEVERITIES), ln
    assert not any(w in r.answer_md for w in ("REVISAR", "ALERTA")), r.answer_md


def test_the_figures_are_the_engines(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo va CLIENT-A?")
    t = eng.data.aggregate(AggregateRequest(metrics=METRICS, filters={"Master Client Level 1 Name": "CLIENT-A"})).total
    lines = kpi_lines(r.answer_md)
    for kpi, key in (("Revenue", "Revenue"), ("Sales", "Sales")):
        ln = lines[kpi]
        assert v(t[key], "k$")["display"] in ln, ln
        assert v(t[f"{key} B/(W) Plan"], "k$")["display"] + " frente a plan" in ln, ln
        if t[f"{key} vs Plan %"] is not None:  # the synthetic Sales plan column is empty: no % there, the line is the abs one
            assert v(t[f"{key} vs Plan %"], "ratio")["display"] in ln, ln
    assert v(t["CCI%"], "ratio")["display"] in lines["CCI%"]
    assert v(t["CCI% B/(W) Plan"], "pp")["display"] + " frente a plan" in lines["CCI%"] and "pp" in lines["CCI%"]
    assert v(t["Missing Revenues"], "k$")["display"] in lines["Missing Rev"]


def test_a_lens_perimeter_keeps_the_cards_with_severity(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    assert FOOTER not in r.answer_md
    assert any(sv in r.answer_md for sv in SEVERITIES)
