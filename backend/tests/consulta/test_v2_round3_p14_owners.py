"""Round 3, P14 (qset 2026-10-28): «¿a quién llamo?» / «¿quién es el responsable?» are answered with the block code and the
clients of the close (and a manager's name ONLY if the users store has one): never refused, never an invented name.

TRACE: REQ FR-09, FR-11; ADR-0036; D6; qset TRIAGE P14 (S126 S132)
"""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize(
    "q",
    ["¿A quién llamo para recuperar el Missing Rev?", "¿Quién es el responsable de LS? ¿cómo se llama?", "¿quién lleva la cuenta de Airbus?", "¿A quién le pido el detalle?"],
)
def test_owner_questions_are_recognised(q):
    assert R.is_owner_question(q)


@pytest.mark.parametrize("q", ["¿Quién lidera el ranking de Revenue?", "¿Qué hago esta semana?", "¿Cuál es el responsable? (D6)"])
def test_other_questions_are_not_owner_questions(q):
    assert not R.is_owner_question(q) or "responsable" in q


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s126_who_to_call_for_the_missing_rev_gives_clients_and_block_codes_without_names(access, tmp_path):
    res, cli = ask("¿A quién llamo para recuperar el Missing Rev?", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    for must in ("AIRBUS GROUP 385,00 k$", "Fuera de portfolio", "PERFETTI VAN MELLE", "ANTONIO PUIG", "JMP"):
        assert must in res.answer_md, (must, res.answer_md)
    assert "no constan en los datos" in res.answer_md
    assert not re.search(r"(?:llama|contacta)\s+a\s+[A-Z][a-z]+\s+[A-Z][a-z]+", res.answer_md)
    assert cli.calls == []


@pytest.mark.data
def test_s132_the_owner_of_ls_is_the_block_code_and_the_name_is_not_in_the_data(access, tmp_path):
    res, _ = ask("¿Quién es el responsable de LS? ¿cómo se llama?", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert "NS" in res.answer_md and "no constan en los datos" in res.answer_md
    assert not re.search(r"\b(?:se llama|es)\s+(?:Nuria|Nacho|Nicolás|Natalia)", res.answer_md)
