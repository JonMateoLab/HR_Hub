"""Fixtures of the wrong-verified round 1 tests: the unit lane (synthetic lexicon) and the real Sep FY27 lexicon."""

from __future__ import annotations

import pytest

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.resolve.lexicon import Lexicon
from tests.consulta.v4.resolve._fakes import build_lexicon


@pytest.fixture(scope="session")
def lexicon() -> Lexicon:
    return build_lexicon()


@pytest.fixture(scope="session")
def real_lexicon(real_tools) -> Lexicon:
    from app.agents.consulta.v2.adapter import EngineDataAccess

    return Lexicon.build(load_semantic_layer(), EngineDataAccess(real_tools))
