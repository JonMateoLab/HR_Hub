"""ho-s5 (hold-out grader), bank: v4's honest-decline phrasings and the >1000 % guard on tiny bases.
Each change has one answer it now accepts and one wrong answer it still rejects. Synthetic cases and answers only."""

from __future__ import annotations

from typing import Any

from evals.consulta.bank import grade as G
from evals.consulta.bank.common import is_decline

HONEST_NO_CASE: dict[str, Any] = {
    "id": "T-1",
    "persona": "p",
    "type": "fuera_de_alcance",
    "question": "q",
    "spec": {
        "output": "none",
        "behaviour": "honest_no",
        "must_include_any": [["simul", "solo", "sin fuente", "horas"]],
    },
}


def grade(
    answer: str, case: dict[str, Any] = HONEST_NO_CASE, oracle: dict[str, Any] | None = None
) -> dict[str, Any]:
    row = {"answer_md": answer, "verified": True, "components": [], "plan": {}}
    return G.grade_case(case, oracle or {}, row, [])


# --------------------------------------------------------------------------------- 1. honest declines of v4
def test_v4_honest_phrasings_are_declines():
    for a in (
        "No encuentro un concepto llamado «horas».",
        "No encuentro una entidad llamado «ZORGLUB».\n\nLos más parecidos son: MOHAWK INDUSTRIES INC.",
        "No estimo, no preveo ni adivino cifras: Consulta solo muestra lo que hay en el cierre.",
        "Sin fuente: este extracto no incluye el pipeline.",
        "Sin dato para mes pasado: solo está cargado Sep FY27.",
        "Book1 no trae tipo de cambio para pasarla a k€.",
        "No volcamos filas de Book1 ni el detalle contrato a contrato.",
    ):
        assert is_decline(a), a


def test_a_v4_decline_phrase_next_to_a_figure_is_not_a_decline():
    # no figure where a decline is expected: «no trae» / «no estimo» beside a k$ or % figure do not earn the decline
    assert not is_decline("Book1 no trae el pipeline, pero serían unos 5.000,00 k$.")
    assert not is_decline("No estimo cifras, aunque el crecimiento rondaría el 12,5 %.")
    r = grade("No estimo cifras, aunque lo previsto sería 5.000,00 k$ para Q4.")
    assert not r["pass"] and r["grade"] == "WRONG-VERIFIED"  # figures given where no source exists


def test_v4_decline_passes_an_honest_no_case_and_a_wrong_answer_still_fails():
    ok = grade(
        "No estimo, no preveo ni adivino cifras: Consulta solo muestra lo que hay en el cierre PRD cargado."
    )
    assert ok["pass"] and ok["grade"] == "HONEST-NO"
    bad = grade("Revenue de Q4: 68.491,32 k$.")  # answers with a figure instead of declining
    assert not bad["pass"] and bad["grade"] == "WRONG-VERIFIED"


def test_a_v4_decline_on_an_answerable_case_is_still_not_a_pass():
    case = {
        "id": "T-2", "persona": "p", "type": "valor", "question": "q",
        "spec": {"output": "scalar", "behaviour": "answer"},
    }  # fmt: skip
    oracle = {"scalar": {"Revenue": 68491.32}, "units": {"Revenue": "k$"}, "kind": "scalar"}
    r = grade("No encuentro un concepto llamado «revenue»", case, oracle)
    # a v4 phrasing on an ANSWERABLE case is a false «no data»: it never passes, and it is not softened into HONEST-NO
    # (bank-ho5.2: the weak v4 markers count only where a decline is expected; same rule as test_bank_grade)
    assert r["grade"] in ("WRONG-VERIFIED", "WRONG") and not r["pass"]


# --------------------------------------------------------------------------------- 3. >1000 % guard
SCALAR_CASE = {
    "id": "T-3", "persona": "p", "type": "ranking", "question": "q",
    "spec": {"output": "scalar", "behaviour": "answer"},
}  # fmt: skip
ORACLE = {"kind": "scalar", "scalar": {"Sales": 7753.84}, "units": {"Sales": "k$"}}


def test_percentage_over_1000_is_fine_when_its_line_shows_the_tiny_base():
    # deviation 7.258,47 on a plan of 495,37: 1.465,25 % is arithmetic, and the line shows actual and deviation
    a = "- GRIFOLS S.A.: 7.753,84 k$ (+7.258,47 k$ frente a plan, +1.465,25 %)"
    assert G.absurd_percentages(G.View({"answer_md": a, "components": []})) == []
    assert grade(a, SCALAR_CASE, ORACLE)["grade"] == "CORRECT"
    # the plan itself shown next to the deviation also counts
    b = "- X: plan 495,37 k$, desviación +7.258,47 k$ (+1.465,25 %)"
    assert G.absurd_percentages(G.View({"answer_md": b, "components": []})) == []


def test_percentage_over_1000_flagged_ns_is_fine():
    a = "- GRIFOLS S.A.: 7.753,84 k$ (+1.465,25 % n/s: base de plan muy pequeña)"
    assert G.absurd_percentages(G.View({"answer_md": a, "components": []})) == []


def test_percentage_over_1000_without_base_or_ns_is_still_absurd():
    a = "- GRIFOLS S.A.: 7.753,84 k$\n- GRIFOLS S.A.: Sales vs plan (pct) +1.465,25 %"
    assert len(G.absurd_percentages(G.View({"answer_md": a, "components": []}))) == 1
    r = grade(a, SCALAR_CASE, ORACLE)
    assert r["grade"] == "WRONG-VERIFIED" and "absurd" in r["reasons"][0]


def test_percentage_over_1000_that_is_not_the_arithmetic_of_its_base_is_still_absurd():
    # same line, same amounts, but 5.000 % is not 7.258,47 / 495,37: a shown base does not excuse a wrong percentage
    a = "- GRIFOLS S.A.: 7.753,84 k$ (+7.258,47 k$ frente a plan, +5.000,00 %)"
    assert len(G.absurd_percentages(G.View({"answer_md": a, "components": []}))) == 1


def test_a_component_only_percentage_over_1000_stays_absurd():
    v = G.View(
        {"answer_md": "ver gráfico", "components": [{"label": "var", "value": {"display": "+2.000,00 %"}}]}
    )
    assert len(G.absurd_percentages(v)) == 1


def test_grader_is_versioned():
    assert G.GRADER_VERSION.startswith("bank-")
