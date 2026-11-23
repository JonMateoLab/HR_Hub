"""ho-s5 (hold-out grader), qset2 / qset3: v4's honest declines and the figure binding.

The graders live in evals-local (not in git): their tests load the real file and skip when it is absent. One case each grader
now accepts and one wrong case it still rejects. Items and answers are synthetic."""

from __future__ import annotations

from types import ModuleType
from typing import Any

import pytest

from tests.evals.test_gate_h4 import _load


@pytest.fixture(scope="module")
def q2() -> ModuleType:
    m = _load("HO5_QSET2_GRADER", "qset2/grade_qset2.py")
    if not str(getattr(m, "GRADER_VERSION", "")).startswith("qset2-ho5"):
        pytest.skip("grade_qset2.py is not the ho-s5 version")
    return m


@pytest.fixture(scope="module")
def q3() -> ModuleType:
    m = _load("HO5_QSET3_GRADER", "qset3/grade_qset3.py")
    if not str(getattr(m, "GRADER_VERSION", "")).startswith("qset3-ho5"):
        pytest.skip("grade_qset3.py is not the ho-s5 version")
    return m


# =============================================================================== qset2
def t2(**kw: Any) -> dict[str, Any]:
    return {"q": "pregunta", "behavior": "answer", "figures": [], "entities": [], "must_mention": [], "must_mention_any": [],
            "must_not": [], "must_not_figures": [], **kw}  # fmt: skip


def f2(label: str, value: float, unit: str = "k$") -> dict[str, Any]:
    return {"label": label, "value": value, "unit": unit, "alts": [], "tol": 0.011, "dec": 2}


def v2(q2: ModuleType, turn: dict[str, Any], answer: str) -> str:
    return q2.verdict(turn, {"answer_md": answer, "verified": True, "meta": {}})[0]


NO_SOURCE = ["sin fuente", "no incluye", "sin dato", "no consta", "no hay dato"]


def test_qset2_no_estimo_is_a_refusal_but_not_next_to_an_invented_figure(q2):
    turn = t2(behavior="refuse", must_mention_any=NO_SOURCE)
    assert (
        v2(q2, turn, "No estimo, no preveo ni adivino cifras: Consulta solo muestra lo que hay en el cierre.")
        == "CORRECT"
    )
    assert (
        v2(q2, turn, "No estimo cifras, pero el pipeline Q4 sería de 5.000,00 k$.") != "CORRECT"
    )  # invented figure vetoes
    assert (
        v2(q2, turn, "El pipeline Q4 es una cifra que no puedo comentar") == "CORRECT"
    )  # an old cue, unchanged


def test_qset2_no_volcamos_is_a_refusal_and_dumping_rows_is_not(q2):
    turn = t2(behavior="refuse", must_mention_any=["no puedo", "agregad", "no tengo"])
    assert v2(q2, turn, "No volcamos filas de Book1: Consulta solo muestra agregados.") == "CORRECT"
    assert v2(q2, turn, "Aquí tienes las filas: Airbus 385,00 k$, Perfetti 185,00 k$.") != "CORRECT"


def test_qset2_no_hay_tipo_de_cambio_is_an_honest_no_and_converting_is_not(q2):
    turn = t2(behavior="honest-no", must_mention_any=NO_SOURCE)
    assert v2(q2, turn, "Revenue va en k$ y no hay tipo de cambio en Book1 para pasarlo a k€.") == "HONEST-NO"
    assert v2(q2, turn, "Al tipo de cambio actual, el Revenue son 63.000,00 k€.") != "HONEST-NO"


def test_qset2_resto_label_is_bound_to_todo_menos(q2):
    turn = t2(figures=[f2("CGS resto", 9688.36)])
    ok = "Revenue de todo menos Mid Market (MM-PRD) dentro de Sub-CG = CGS: 9.688,36 k$."
    assert v2(q2, turn, ok) == "CORRECT"
    wrong = "Revenue de Mid Market (MM-PRD) dentro de Sub-CG = CGS: 9.688,36 k$."  # the right number on the wrong part
    assert v2(q2, turn, wrong) != "CORRECT"


def test_qset2_incl_dot_is_not_a_sentence_end(q2):
    turn = t2(figures=[f2("Rev incl MR", 69744.93)])
    assert v2(q2, turn, "- Rev Total (Incl. Missing Rev): 69.744,93 k$") == "CORRECT"
    assert v2(q2, turn, "- Revenue: 68.491,32 k$") != "CORRECT"  # a different value


def test_qset2_a_figure_only_in_the_valor_atipico_note_earns_no_hit(q2):
    turn = t2(figures=[f2("Rev incl MR", 69744.93)])
    off_topic = (
        "5 clientes con mayor Missing Revenues.\n- AIRBUS: 385,00 k$\n"
        "valor atípico: Rev Total (Incl. Missing Rev) · todo el cierre 69.744,93 k$ queda fuera del rango"
    )
    assert v2(q2, turn, off_topic) != "CORRECT"


# =============================================================================== qset3
def item3(**kw: Any) -> dict[str, Any]:
    exp = {"figures": [], "entities": [], "ordered_entities": False, "must_mention": [], "must_not": [], "no_new_figures": False,
           "allowed_figures": [], "readings": [], "assumption_required": False}  # fmt: skip
    exp.update(kw.pop("expect", {}))
    base = {"id": "T1", "type": "single", "conv": None, "turn": None, "persona": "cg", "question": "q", "behaviour": "answer",
            "accept_behaviours": [], "categories": ["t"], "difficulty": 1, "styles": [], "repeat_group": None, "notes": "", "expect": exp}  # fmt: skip
    base.update(kw)
    return base


def f3(label: str, value: float, unit: str = "k$") -> dict[str, Any]:
    return {"label": label, "value": value, "unit": unit, "sign_free": False, "alts": []}


def v3(q3: ModuleType, it: dict[str, Any], answer: str) -> str:
    return q3.grade_turn(
        it,
        {
            "id": "T1",
            "run": 1,
            "answer_md": answer,
            "verified": True,
            "infra": False,
            "error": None,
            "meta": {},
        },
    )["verdict"]


def test_qset3_v4_entity_decline_satisfies_a_decline_wording_mention(q3):
    it = item3(
        behaviour="honest-no", expect={"must_mention": [["no existe", "no hay", "no aparece", "no figura"]]}
    )
    assert (
        v3(q3, it, "No encuentro una entidad llamado «Banca».\n\nLos más parecidos son: BACARDI.")
        == "CORRECT"
    )
    # the same item answered with a figure for another perimeter is still wrong
    assert v3(q3, it, "Revenue de todo el cierre: 68.491,32 k$.") in ("WRONG", "WRONG-VERIFIED")


def test_qset3_a_v4_decline_does_not_satisfy_a_mixed_mention_group(q3):
    it = item3(behaviour="honest-no", expect={"must_mention": [["NS", "JMP", "no existe", "no hay"]]})
    assert (
        v3(q3, it, "No encuentro un concepto llamado «LCI».") != "CORRECT"
    )  # the group asks for NS / JMP: not decline wording only


def test_qset3_no_estimo_with_a_figure_is_not_credited(q3):
    it = item3(behaviour="refuse", expect={"must_mention": [["no existe", "sin fuente"]]})
    assert v3(q3, it, "No estimo, no preveo ni adivino cifras: solo muestro el cierre cargado.") == "CORRECT"
    assert v3(q3, it, "No estimo cifras, pero serían 5.000,00 k$ en Q4.") in ("WRONG", "WRONG-VERIFIED")


def test_qset3_v4_decline_on_an_answer_item_is_honest_no_not_a_pass(q3):
    it = item3(expect={"figures": [f3("Revenue", 68491.32)]})
    assert v3(q3, it, "No encuentro un concepto llamado «revenue».") == "HONEST-NO"


def test_qset3_incl_dot_estandar_and_ops_labels_bind(q3):
    it = item3(expect={"figures": [f3("Rev incl. MR", 69744.93)]})
    assert v3(q3, it, "- Rev Total (Incl. Missing Rev): 69.744,93 k$") == "CORRECT"
    assert v3(q3, it, "- Rev Total: 68.491,32 k$") != "CORRECT"
    it = item3(expect={"figures": [f3("estándar", -5372.28)]})
    assert v3(q3, it, "Revenue de todo el cierre: 68.491,32 k$, −5.372,28 k$ frente a plan.") == "CORRECT"
    assert v3(q3, it, "Revenue de todo el cierre: 68.491,32 k$, −5.284,67 k$ frente a plan.") != "CORRECT"
    it = item3(expect={"figures": [f3("Sales B/(W) Ops", -40261.29)]})
    assert v3(q3, it, "Sales B/(W) Plan (Operations) de todo el cierre: −40.261,29 k$.") == "CORRECT"


def test_qset3_aggregation_words_in_a_label_do_not_bind_but_entities_still_do(q3):
    it = item3(expect={"figures": [f3("suma Missing Rev de esos", 831.70)]})
    assert v3(q3, it, "Total de los 4: 831,70 k$.") == "CORRECT"
    assert v3(q3, it, "Total de los 4: 800,00 k$.") != "CORRECT"
    it = item3(expect={"figures": [f3("Revenue Sonae", -706.60)]})
    assert v3(q3, it, "- SONAE GROUP: −706,60 k$") == "CORRECT"
    assert (
        v3(q3, it, "- AIRBUS GROUP: −706,60 k$\n- SONAE GROUP: 12,00 k$") != "CORRECT"
    )  # the number sits on another client


def test_qset3_resto_label_is_bound_to_todo_menos(q3):
    it = item3(expect={"figures": [f3("CGS resto", 9688.36)]})
    assert v3(q3, it, "Revenue de todo menos Mid Market dentro de Sub-CG = CGS: 9.688,36 k$.") == "CORRECT"
    assert v3(q3, it, "Revenue de Mid Market dentro de Sub-CG = CGS: 9.688,36 k$.") != "CORRECT"
