"""Round 4, P1 (qset 2026-10-28): the unknown-client check was too strict. A curated alias («ECI» = CORTE INGLES) or a typo of
the name («Ferovial») is the client named, so the plan is not rejected as «filtro que no sale de la pregunta» (S208, S317
answered «No he entendido»); a made-up name still gets the honest «No encuentro un cliente llamado X» (bank AD-21).

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset TRIAGE P1 (S159 S208 S317)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.tools import _fuzzy_client
from app.agents.consulta.v2 import perimeter as P
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask

NAMES = ["GRUPO FERROVIAL, S.A", "SANOFI", "NOVARTIS", "ANTONIO PUIG, S.A.", "CORTE INGLES S.A., E", "INDITEX"]


@pytest.mark.parametrize(
    "typed,canonical",
    [("Ferovial", "GRUPO FERROVIAL, S.A"), ("Sanofy", "SANOFI"), ("Novatis", "NOVARTIS"), ("Puig", None)],
)
def test_a_close_typo_resolves_to_one_client(typed, canonical):
    assert _fuzzy_client(typed, NAMES) == canonical


@pytest.mark.parametrize("made_up", ["ZORGLUB", "Zorglub Industries", "Banco Imaginario", "Zzzz"])
def test_a_made_up_name_never_resolves(made_up):
    assert _fuzzy_client(made_up, NAMES) is None


def test_two_look_alikes_are_ambiguous():
    assert _fuzzy_client("Alberti", ["GRUPO ALBERTO SA", "GRUPO ALBERTA SA"]) is None


@pytest.mark.parametrize(
    "q,value,ok",
    [
        ("ECI: revenue, plan de revenue, margen y B2B", "CORTE INGLES S.A., E", True),
        ("cual es el marjen cci de Ferovial", "GRUPO FERROVIAL, S.A", True),
        ("Missing Rev de Puig", "ANTONIO PUIG, S.A.", True),
        ("revenue de Inditex", "GRUPO FERROVIAL, S.A", False),
        ("margen de la eci", "INDITEX", False),
    ],
)
def test_provenance_accepts_aliases_and_typos(q, value, ok):
    assert P.client_named(value, q) is ok


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s317_typo_ferovial_gets_its_cci(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["CCI%"], "perimeter": {"filters": {"Master Client Level 1 Name": "GRUPO FERROVIAL, S.A"}}}
    res, _ = ask("cual es el marjen cci de Ferovial", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "−17,29 %" in res.answer_md


@pytest.mark.data
def test_s208_eci_alias_four_metrics(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "CCI%", "B2B"],
            "perimeter": {"filters": {"Master Client Level 1 Name": "CORTE INGLES S.A., E"}}}  # fmt: skip
    res, _ = ask("ECI: revenue, plan de revenue, margen y B2B", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    for m in ("5.002,01 k$", "4.894,40 k$", "28,82 %"):
        assert m in res.answer_md, (m, res.answer_md)


@pytest.mark.data
def test_fuzzy_never_invents_a_client_in_the_close(access):
    names = list(access.dimension_values("Master Client Level 1 Name", 2000))
    assert _fuzzy_client("ZORGLUB", names) is None
    assert _fuzzy_client("Ferovial", names) == "GRUPO FERROVIAL, S.A"


@pytest.mark.data
def test_s159_puig_planned_as_a_sub_cg_is_re_pointed_to_the_client(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Missing Revenues"], "perimeter": {"filters": {"Sub-CG": "Puig"}}}
    res, _ = ask("Missing Rev de Puig", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "143,70 k$" in res.answer_md and "ANTONIO PUIG" in res.answer_md


@pytest.mark.data
def test_a_real_sub_cg_is_never_moved_and_a_made_up_name_stays_an_error(access):
    from app.agents.consulta.v2.perimeter import repoint_misplaced_clients

    assert repoint_misplaced_clients({"Sub-CG": "LS"}, access) == {"Sub-CG": "LS"}
    assert repoint_misplaced_clients({"Sub-CG": "Zorglub"}, access) == {"Sub-CG": "Zorglub"}
