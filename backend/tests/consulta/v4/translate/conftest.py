from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from tests.consulta.v4.translate.seeds import lexicon as build


@pytest.fixture(scope="session")
def lex():
    return build()


@pytest.fixture(scope="session")
def cat():
    return load_catalog()
