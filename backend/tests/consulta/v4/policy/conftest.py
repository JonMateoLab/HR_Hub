"""Fixtures of the policy-rule tests: the UNIT-lane lexicon (the catalog over a small fake close)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.resolve.lexicon import Lexicon
from tests.consulta.v4.resolve._fakes import build_lexicon


@pytest.fixture(scope="session")
def lexicon() -> Lexicon:
    return build_lexicon()
