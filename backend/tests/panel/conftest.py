"""Mi panel fixtures: the synthetic API fixtures of tests/api, plus an engine over the SAME state whose translator
fails the test if it is ever called (a card is recomputed with NO LLM)."""

from __future__ import annotations

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.agents.consulta.v4 import pipeline
from app.agents.consulta.v4.translate.backends import Translator
from tests.api.conftest import _no_real_claude, synthetic_client, synthetic_state  # noqa: F401  (fixtures)
from tests.consulta.v4.e2e_support import data_access, make_engine


class SpyTranslator(Translator):
    """Any call is a failure of the Mi panel contract: the plan IS the definition, nothing is translated."""

    name = "spy"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def complete(self, system, user, *, timeout_s):  # noqa: ANN001
        self.calls.append(user)
        raise AssertionError("Mi panel must never call the translator / LLM")

    def translate(self, *a, **k):  # noqa: ANN002, ANN003
        self.calls.append("translate")
        raise AssertionError("Mi panel must never call the translator / LLM")


@pytest.fixture()
def spy() -> SpyTranslator:
    return SpyTranslator()


@pytest.fixture()
def tools(synthetic_state, tmp_path) -> ConsultaTools:  # noqa: F811
    rec = SessionRecorder(
        session_file=tmp_path / "s.jsonl", question_id="q-panel", log_path=tmp_path / "l.jsonl"
    )
    return ConsultaTools(synthetic_state, rec)


@pytest.fixture()
def engine(tools, spy):
    eng = make_engine(data_access(tools))
    eng._translator = spy  # noqa: SLF001
    pipeline.set_engine(eng)
    yield eng
    pipeline.set_engine(None)
