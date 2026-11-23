"""bank-ho6.1 (ISSUE-166): a list that declares its cut. Since ISSUE-116 the engine shows the first N rows of a long list and SAYS it («Muestro 5 de 14
<población>; el resto suma X»). The grader asked for every row and called the verified, correct, declared prefix WRONG-VERIFIED (CG-26#2, CL-08,
MM-16#1 of the recorded run). It now accepts the declared prefix ONLY when it IS the prefix: every shown row is one of the first N of the oracle (same
order, same figures) and the declared total is the oracle's group count (±2: small accounts, materiality). It never softens a wrong list: a wrong
row, a wrong order, a wrong figure or a cut that is not declared are graded as before. Synthetic cases and answers only."""

from __future__ import annotations

from typing import Any

from evals.consulta.bank import grade as G

CASE: dict[str, Any] = {
    "id": "T-1", "persona": "p", "type": "ranking", "question": "q",
    "spec": {"output": "breakdown", "behaviour": "answer"},
}  # fmt: skip
ROWS = [{"label": f"GRP{c}", "values": {"Revenue": v}} for c, v in zip("ABCDEFGH", (900.0, 800.0, 700.0, 600.0, 500.0, 400.0, 300.0, 200.0), strict=True)]
ORACLE = {"kind": "breakdown", "ok": True, "units": {"Revenue": "k$"}, "order": {"by": "Revenue", "dir": "desc"}, "count": 8, "rows": ROWS}


def _line(label: str, v: float) -> str:
    return f"- {label}: {v:,.2f} k$".replace(",", "X").replace(".", ",").replace("X", ".")


def _answer(rows, cut: str | None = "Muestro {k} de {m} grupos; el resto suma 1.000,00 k$.", m: int = 8) -> dict[str, Any]:
    body = "\n".join(_line(r["label"], r["values"]["Revenue"]) for r in rows)
    text = f"{len(rows)} grupos con mayor Revenue.\n\n{body}\n\n" + (cut.format(k=len(rows), m=m) if cut else "")
    return {"answer_md": text, "verified": True, "components": [], "plan": {}}


def grade(row, oracle=ORACLE):
    return G.grade_case(CASE, oracle, row, [])


def test_the_version_is_bumped():
    assert G.GRADER_VERSION == "bank-ho6.4"


def test_a_declared_prefix_in_the_oracle_order_is_correct():
    r = grade(_answer(ROWS[:5]))
    assert r["pass"] and r["grade"] == "CORRECT", r
    assert any("declared cut" in x for x in r["reasons"]), r


def test_the_whole_list_is_still_correct():
    assert grade(_answer(ROWS, cut=None))["grade"] == "CORRECT"


def test_a_cut_that_is_not_declared_is_still_partial():
    r = grade(_answer(ROWS[:5], cut=None))
    assert not r["pass"] and r["grade"] != "CORRECT", r


def test_a_declared_cut_with_a_wrong_row_is_still_wrong():
    rows = [*ROWS[:4], {"label": "GRPZ", "values": {"Revenue": 500.0}}]  # the fifth row is not the oracle's
    r = grade(_answer(rows))
    assert not r["pass"] and r["grade"] in ("PARTIAL", "WRONG-VERIFIED"), r


def test_a_declared_cut_in_the_wrong_order_is_still_rejected():
    rows = [ROWS[1], ROWS[0], *ROWS[2:5]]
    r = grade(_answer(rows))
    assert not r["pass"], r


def test_a_declared_cut_with_a_wrong_figure_is_still_rejected():
    rows = [*ROWS[:4], {"label": "GRPE", "values": {"Revenue": 555.0}}]
    r = grade(_answer(rows))
    assert not r["pass"], r


def test_a_declared_total_that_is_not_the_oracles_is_not_taken():
    r = grade(_answer(ROWS[:5], m=40))  # «5 de 40» when the oracle has 8 groups: the cut is not of this list
    assert not r["pass"], r


def test_a_prefix_that_skips_the_best_rows_is_not_a_cut_of_the_oracle():
    r = grade(_answer(ROWS[2:7]))  # rows 3..7 declared as «Muestro 5 de 8»: the worst-first list lost its head
    assert not r["pass"], r


def test_the_declared_total_may_be_the_raw_group_count():
    oracle = {**ORACLE, "count": 5, "n_groups_raw": 8}  # three groups with an undefined value are dropped by the oracle, not by the engine
    assert grade(_answer(ROWS[:5], m=8), oracle)["pass"]
    assert not grade(_answer(ROWS[:5], m=20), oracle)["pass"]
