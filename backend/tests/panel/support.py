"""Helpers: answer a question with a RECORDED plan (no model), and read back what Mi panel would pin."""

from __future__ import annotations

from typing import Any

from app.agents.consulta.v4.state.model import ConversationState
from tests.consulta.v4.e2e_support import REV, ask, q1, s

CLIENT = "Master Client Level 1 Name"


def revenue_by_client_plan() -> dict[str, Any]:
    return q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": CLIENT}], limit=5,
                order={"by": REV, "dir": "desc"}))  # fmt: skip


def answer(eng, question: str = "revenue por cliente", plan: dict | None = None):
    """The recorded-plan answer of the real engine; the translator of `eng` is replaced after, so it can be a spy."""
    spy = eng._translator  # noqa: SLF001
    from app.agents.consulta.v4.translate.backends import ReplayTranslator

    eng._translator = ReplayTranslator()  # noqa: SLF001
    try:
        return ask(eng, question, plan or revenue_by_client_plan())
    finally:
        eng._translator = spy  # noqa: SLF001


def executed_plan(res) -> dict[str, Any]:
    st = ConversationState.from_json(res.meta["state_json"])
    assert st is not None and st.focus is not None
    return st.focus.query.model_dump(mode="json")
