"""K26#1: the «Perímetro: …» footer of a list cut by a condition names the rows SHOWN, not the base list it was cut from.
The trace / provenance keep the whole perimeter. Synthetic close: three Sub-CG top the ranking, only LS is under plan."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")


@pytest.fixture()
def top3(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(
        eng,
        "Los tres Sub-CG con más revenue frente al plan",
        q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Sub-CG"}],
             order={"by": REV, "dir": "desc"}, limit=3)),
    )  # fmt: skip
    assert r1.meta["outcome"] in OK, r1.answer_md
    return eng, r1


def footer(answer_md: str) -> str:
    return answer_md.split("*Perímetro:")[1]


def test_footer_after_keeping_the_negatives_names_only_the_row_shown(top3):
    eng, r1 = top3
    r2 = ask(eng, "Quédate solo con los negativos.", state=r1.meta["state_json"])
    assert r2.meta["outcome"] in OK, r2.answer_md
    body = r2.answer_md.split("*Perímetro:")[0]
    assert "LS" in body and "I&S" not in body
    foot = footer(r2.answer_md)
    assert "LS" in foot and "I&S" not in foot and "Top Client" not in foot, foot
    assert "I&S" in str(r2.meta["state_json"]["focus"]["query"]), "the state / trace keep the full perimeter"
