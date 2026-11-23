"""Gate h4.2 (ISSUE-166, bank CT-19#1): a follow-up whose HISTORY turn crashed is not a turn the engine can answer. The history turns of the bank and of
golden are not graded, so a timeout there disappeared and the follow-up (asked with no context) came out WRONG-VERIFIED («¿y en el Sub-CG 0?» answered as
a Revenue question). It is now an ENGINE-FAIL (INFRA for a transport fault): it stays in every denominator and is no longer counted as a wrong answer
the engine gave. A history turn that answered, or a turn with no history, is untouched. Synthetic set."""

from __future__ import annotations

from typing import Any

from evals.consulta.gate.common import GATE_VERSION, Graded
from evals.consulta.gate.sets import EvalSet, TurnSpec, Unit


class Tiny(EvalSet):
    name = "tiny"

    def units(self) -> list[Unit]:
        return [
            Unit("A", [TurnSpec("A", 0, "primera", graded=False), TurnSpec("A", 1, "¿y en X?")]),
            Unit("B", [TurnSpec("B", 0, "sola")]),
        ]

    def grade_turn(self, spec: TurnSpec, rec: dict[str, Any]) -> Graded:
        return Graded(spec.id, spec.turn, 0, "WRONG-VERIFIED", False)  # what the answer would be graded as, history aside


def recs(history_error: str | None) -> dict[tuple[str, int], dict[str, Any]]:
    return {
        ("A", 0): {"answer_md": "", "error": history_error},
        ("A", 1): {"answer_md": "Revenue de X: 1,00 k$", "verified": True},
        ("B", 0): {"answer_md": "ok", "verified": True},
    }


def verdicts(history_error: str | None) -> dict[str, str]:
    return {g.id: g.verdict for g in Tiny().grade_run(recs(history_error), 1)}


def test_the_version_is_bumped():
    assert GATE_VERSION == "h4.2"


def test_a_follow_up_whose_history_timed_out_is_an_engine_fail_not_a_wrong_answer():
    v = verdicts("ConsultaUnavailable: Consulta no disponible: tiempo de espera agotado")
    assert v["A"] == "ENGINE-FAIL", v
    assert v["B"] == "WRONG-VERIFIED", v  # a turn with no history is graded as before


def test_a_transport_fault_in_the_history_is_infra():
    assert verdicts("Connection refused: network down")["A"] == "INFRA"


def test_a_history_that_answered_leaves_the_follow_up_graded_as_before():
    assert verdicts(None)["A"] == "WRONG-VERIFIED"


def test_the_detail_says_which_history_turn_failed():
    g = next(x for x in Tiny().grade_run(recs("boom"), 1) if x.id == "A")
    assert g.passed is False and "history" in (g.detail or "") and "boom" in (g.detail or "")
