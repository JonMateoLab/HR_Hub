from __future__ import annotations

import pytest

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.resolve.lexicon import Lexicon


@pytest.fixture(scope="session")
def real_lexicon(real_tools) -> Lexicon:
    from app.agents.consulta.v2.adapter import EngineDataAccess

    return Lexicon.build(load_semantic_layer(), EngineDataAccess(real_tools))
