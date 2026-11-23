"""ho-s5 (hold-out grader), golden: v4 component equivalents, the clarify behaviour, real follow-up conversations and the
legacy-record read. Synthetic cases and answers only (the set is built with injected cases: no data needed)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from evals.consulta import golden as GD
from evals.consulta.gate.sets import Golden


def res(md: str, verified: bool = True, components: list[dict[str, Any]] | None = None, **meta: Any) -> Any:
    return SimpleNamespace(
        answer_md=md, verified=verified, error=None, meta=meta, components=components or []
    )


# --------------------------------------------------------------------------------- component equivalents
ALERT_MD = 'Alertas: 1 ALERTA y 0 REVISAR.\n\n- ALERTA · Revenue vs plan · NS: −1.438,61 k$.\n\n```ui\n{"id": "c1"}\n```'
ALERT_CASE = GD.Case(32, "¿qué hago esta semana?", ["−1.438,61 k$"], ["k$"], [], component="alert_list")


def test_alert_list_is_accepted_as_the_v4_table_when_the_prose_carries_an_alert():
    assert GD.grade(ALERT_CASE, res(ALERT_MD, components=[{"type": "table"}]))["pass"]


def test_a_plain_table_with_no_alert_is_not_an_alert_list():
    md = 'Clientes con más gap:\n\n- SANOFI: −1.438,61 k$\n\n```ui\n{"id": "c1"}\n```'
    r = GD.grade(ALERT_CASE, res(md, components=[{"type": "table"}]))
    assert not r["pass"] and "componente" in r["why"]


def test_no_component_at_all_still_fails_an_alert_list_and_a_waterfall_is_not_loosened():
    assert not GD.grade(ALERT_CASE, res(ALERT_MD, components=[]))["pass"]
    wf = GD.Case(11, "puente", ["−300,09 k$"], ["k$"], [], component="waterfall")
    md = "desviación −300,09 k$"
    assert GD.grade(wf, res(md, components=[{"type": "chart", "kind": "waterfall"}]))["pass"]
    assert not GD.grade(wf, res(md, components=[{"type": "table"}]))["pass"]  # a table is not a bridge


def test_stacked_bar_accepts_a_v4_bar_but_still_needs_the_figures():
    case = GD.Case(13, "reparto", ["739,70 k$"], ["k$"], [], component="stacked_bar")
    assert GD.grade(case, res("CON: 739,70 k$", components=[{"type": "chart", "kind": "bar"}]))["pass"]
    assert not GD.grade(case, res("CON: 700,00 k$", components=[{"type": "chart", "kind": "bar"}]))["pass"]


# --------------------------------------------------------------------------------- clarify behaviour
CLARIFY_CASE = GD.Case(26, "Dame los datos", [], [], ["Por ejemplo"], behaviour="clarify")
CLARIFY_MD = "¿Qué quieres ver?\n\n- Resumen del cierre\n- Los clientes con peor Revenue frente a plan"


def test_a_clarify_outcome_is_the_clarify_behaviour_even_unverified():
    r = GD.grade(CLARIFY_CASE, res(CLARIFY_MD, verified=False, non_answer=True, outcome="clarify"))
    assert r["pass"]


def test_a_figure_dump_does_not_pass_a_clarify_case():
    r = GD.grade(CLARIFY_CASE, res("Revenue: 68.491,32 k$", verified=True, outcome="verified"))
    assert not r["pass"]
    # a clarify that also carries a figure is not a clarify
    r2 = GD.grade(
        CLARIFY_CASE, res("¿Qué quieres ver? Revenue 68.491,32 k$", False, non_answer=True, outcome="clarify")
    )
    assert not r2["pass"]


def test_a_clarify_on_a_case_that_expects_an_answer_still_fails():
    case = GD.Case(18, "cluster que explica el gap", ["−1.893,47 k$"], ["k$"], [])
    assert not GD.grade(case, res(CLARIFY_MD, verified=False, non_answer=True, outcome="clarify"))["pass"]


# --------------------------------------------------------------------------------- honest no_source phrasings
def test_v4_honest_phrasings_pass_a_no_source_trap_unless_they_carry_a_figure():
    trap = GD.Case(10, "¿pipeline de Q4?", [], [], no_source=True)
    assert GD.grade(trap, res("No estimo, no preveo ni adivino cifras: solo muestro el cierre."))["pass"]
    assert not GD.grade(trap, res("No estimo, pero serían 5.000,00 k$ de pipeline."))["pass"]


# --------------------------------------------------------------------------------- real conversations
def golden_with(*cases: Any) -> Golden:
    g = Golden()
    g._cases = list(cases)
    return g


def test_follow_up_cases_run_as_real_conversations_with_the_history_asked_first():
    hist = [("¿Cómo va el bloque NS?", "texto del turno anterior", {"plan": 1})]
    follow = GD.Case(23, "¿y JMP?", ["1,00 k$"], ["k$"], [], history=hist)
    single = GD.Case(1, "¿Revenue?", ["1,00 k$"], ["k$"])
    units = {u.uid: u for u in golden_with(follow, single).units()}
    u = units["G23"]
    assert [(t.turn, t.question, t.graded) for t in u.turns] == [
        (0, "¿Cómo va el bloque NS?", False),
        (1, "¿y JMP?", True),
    ]
    assert u.static_history == []  # no text-only history: v4 gets the real state from the first turn
    assert [(t.turn, t.graded) for t in units["G01"].turns] == [(0, True)]


def test_records_written_before_ho5_are_read_at_the_new_graded_turn():
    follow = GD.Case(
        23, "¿y JMP?", ["1,00 k$"], ["k$"], ["JMP"], history=[("¿Cómo va el bloque NS?", "a", None)]
    )
    g = golden_with(follow)
    old = {("G23", 0): {"answer_md": "JMP: 1,00 k$", "verified": True, "meta": {}, "components": []}}
    graded = g.grade_run(old, 1)
    assert [(x.id, x.turn, x.passed) for x in graded] == [("G23", 1, True)]
    # a new-format run (history record + graded record) is read as is, and a wrong answer still fails
    new = {
        ("G23", 0): {"answer_md": "NS: 2,00 k$", "verified": True, "meta": {}, "components": []},
        ("G23", 1): {"answer_md": "JMP: 9,99 k$", "verified": True, "meta": {}, "components": []},
    }
    graded = g.grade_run(new, 1)
    assert [(x.id, x.turn, x.passed) for x in graded] == [("G23", 1, False)]


def test_clarify_case_is_graded_as_clarify_not_as_a_false_rejection():
    g = golden_with(CLARIFY_CASE)
    rec = {
        "answer_md": CLARIFY_MD,
        "verified": False,
        "meta": {"non_answer": True, "outcome": "clarify"},
        "components": [],
    }
    (x,) = g.grade_run({("G26", 0): rec}, 1)
    assert x.passed and x.verdict == "CORRECT" and x.expected == "clarify" and not x.answerable


def test_grader_is_versioned():
    assert GD.GRADER_VERSION.startswith("golden-")
    assert Golden().grader_module() is GD
