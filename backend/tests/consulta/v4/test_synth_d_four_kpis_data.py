"""ISSUE-075 over the real close: a client, a cluster and a Sub-CG without lens answer the four KPIs from the engine with no
severity; a client with no plan says «sin plan»; a perimeter with Book1 activity and no Missing Rev entry shows 0,00 k$ with the
reason (commit 8e10640); Top Client (a lens) keeps the cards."""

from __future__ import annotations

import pytest

from app.analysis.contracts import AggregateRequest
from app.lenses.common import v
from tests.consulta.v4.e2e_support import ask, data_access, make_engine
from tests.consulta.v4.test_synth_d_four_kpis_e2e import FOOTER, METRICS, OK, kpi_lines

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def _check(eng, q, filters):
    n = len(eng.translator.calls)
    r = ask(eng, q)
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer" and len(eng.translator.calls) == n, r.answer_md
    assert "Asumo" not in r.answer_md and FOOTER in r.answer_md, r.answer_md
    assert not any(w in r.answer_md for w in ("REVISAR", "ALERTA")), r.answer_md
    t = eng.data.aggregate(AggregateRequest(metrics=METRICS, filters=filters)).total
    lines = kpi_lines(r.answer_md)
    assert list(lines) == ["Revenue", "Sales", "CCI%", "Missing Rev"], r.answer_md
    for kpi in ("Revenue", "Sales"):
        assert v(t[kpi], "k$")["display"] in lines[kpi], lines[kpi]
        assert v(t[f"{kpi} B/(W) Plan"], "k$")["display"] in lines[kpi], lines[kpi]
        assert v(t[f"{kpi} vs Plan %"], "ratio")["display"] in lines[kpi], lines[kpi]
    assert v(t["CCI%"], "ratio")["display"] in lines["CCI%"]
    assert v(t["CCI% B/(W) Plan"], "pp")["display"] in lines["CCI%"]
    assert v(t["Missing Revenues"], "k$")["display"] in lines["Missing Rev"]
    return r


def test_a_client(eng):
    _check(eng, "¿cómo va Airbus?", {"Master Client Level 1 Name": "AIRBUS GROUP"})


def test_a_cluster(eng):
    r = _check(eng, "¿cómo va el cluster OEMs?", {"Cluster": "OEMs"})
    assert "OEMs" in r.answer_md.splitlines()[0]


def test_a_sub_cg_without_a_lens(eng):
    _check(eng, "¿cómo va CGS?", {"Sub-CG": "CGS"})


def test_the_headline_number_is_the_v4_answer_of_the_same_client(eng):
    from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, mention, q1, s

    r = ask(eng, "¿cómo va Airbus?")
    one = ask(eng, "Revenue de Airbus frente al plan", q1(s("valor", measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))))
    rev = kpi_lines(r.answer_md)["Revenue"]
    assert one.meta["outcome"] in OK, one.answer_md
    t = eng.data.aggregate(AggregateRequest(metrics=["Revenue", "Revenue B/(W) Plan"], filters={CLIENT: "AIRBUS GROUP"})).total
    assert v(t["Revenue"], "k$")["display"] in one.answer_md and v(t["Revenue"], "k$")["display"] in rev


def test_a_perimeter_with_book1_activity_and_no_missing_rev_entry_says_so(eng):
    r = ask(eng, "¿cómo va el Sub-CG Portugal?")
    assert r.meta["outcome"] in OK, r.answer_md
    mr = kpi_lines(r.answer_md)["Missing Rev"]
    assert "0,00 k$" in mr, mr
    assert "No hay partidas de Missing Rev" in r.answer_md and "sí tiene actividad en Book1" in r.answer_md, r.answer_md


def test_top_client_is_a_lens_and_keeps_the_severity(eng):
    r = ask(eng, "¿cómo va Top Client?")
    assert FOOTER not in r.answer_md and any(w in r.answer_md for w in ("OK", "REVISAR", "ALERTA")), r.answer_md


def test_a_client_with_no_plan_says_sin_plan_and_never_invents_a_deviation(eng):
    r = ask(eng, "¿cómo va V&A Keepler?")
    assert r.meta["outcome"] in OK, r.answer_md
    lines = kpi_lines(r.answer_md)
    assert lines["Revenue"].endswith("; sin plan") and "frente a plan" not in lines["Revenue"], lines
    assert lines["Sales"].endswith("; sin plan") and lines["CCI%"].endswith("; sin plan"), lines
    assert "0,00 k$" in lines["Missing Rev"] and "No hay partidas de Missing Revenues" in r.answer_md, r.answer_md
