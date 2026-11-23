"""Fixtures of the v3 resolve tests: UNIT lane over `_fakes.FakeData`, DATA lane over the real Sep FY27 close."""

from __future__ import annotations

import pytest

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.resolve.lexicon import Lexicon
from tests.consulta.v4.resolve._fakes import FakeData, build_lexicon


@pytest.fixture(scope="session")
def fake_data() -> FakeData:
    return FakeData()


@pytest.fixture(scope="session")
def lexicon() -> Lexicon:
    return build_lexicon()


@pytest.fixture(scope="session")
def real_lexicon(real_tools) -> Lexicon:
    from app.agents.consulta.v2.adapter import EngineDataAccess

    return Lexicon.build(load_semantic_layer(), EngineDataAccess(real_tools))
