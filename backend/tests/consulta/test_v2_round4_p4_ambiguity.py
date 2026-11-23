"""Round 4, P4 (qset 2026-10-28): «el mejor cliente», «dime el top» (no metric, no default) are asked; «¿Cuál es el peor
Sub-CG?» is answered with the Revenue-vs-plan reading and says it assumed it. Product choice, per case, stated in the
known-issues row: a clarification only where the product has NO canonical default.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset TRIAGE P4 (S260 S265 S271)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.pipeline import answer_v2
from tests.consulta.v2_bank import FakeCli, ask


@pytest.mark.parametrize(
    "q,yes",
    [("el mejor cliente", True), ("dime el top", True), ("los mejores clientes", True), ("dime el top 5", True), ("¿cuál es el peor cliente?", True),
     ("el mejor cliente por revenue", False), ("top 5 clientes por revenue", False), ("¿Cuál es el peor Sub-CG?", False),
     ("el mejor cliente frente al plan", False), ("dime el top de LS", False)],
)
def test_bare_ranking_is_recognised(q, yes):
    assert G.is_bare_ranking(q) is yes


def test_with_a_conversation_the_words_refer_to_it():
    assert not G.is_bare_ranking("¿y el mejor?", True) and not G.is_bare_ranking("el mejor cliente", True)


@pytest.mark.parametrize("q", ["el mejor cliente", "dime el top"])
def test_s260_s271_ask_which_metric_without_planner_or_figures(tmp_path, q):
    cli = FakeCli(None)
    res = answer_v2(q, {}, None, run=cli, claude_bin="/bin/claude", data=object(), work_dir=tmp_path, log_path=tmp_path / "l.jsonl")
    assert res.verified and res.answer_md == G.RANKING_CLARIFY and cli.calls == [] and not res.components


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s265_worst_sub_cg_is_answered_with_the_assumption_stated(access, tmp_path):
    plan = {"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"], "group_by": ["Sub-CG"], "n": 1, "order": "asc", "perimeter": {"filters": {}}}
    res, _ = ask("¿Cuál es el peor Sub-CG?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    low = res.answer_md.casefold()
    assert "peor sub-cg en revenue frente al plan" in low and "asumo" in low
    assert "LS −1.166,70 k$" in res.answer_md and "Excluye la cartera de pequeñas cuentas" in res.answer_md


@pytest.mark.data
def test_a_question_that_names_its_metric_carries_no_assumption_note(access, tmp_path):
    plan = {"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"], "group_by": ["Sub-CG"], "n": 1, "order": "asc", "perimeter": {"filters": {}}}
    res, _ = ask("¿Cuál es el peor Sub-CG frente al plan de Revenue?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "Asumo" not in res.answer_md
