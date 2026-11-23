from __future__ import annotations

import pytest

from app.agents.consulta.v4.resolve.lexicon import Lexicon
from tests.consulta.v4.resolve._fakes import build_lexicon


@pytest.fixture(scope="session")
def lexicon() -> Lexicon:
    return build_lexicon()
