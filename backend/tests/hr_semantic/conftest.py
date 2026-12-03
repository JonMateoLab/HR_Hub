"""Fixtures shared with the area tests: the synthetic Talent engine (``eng``) and the synthetic Attrition engine (``at_eng``)."""

from datetime import date

import pytest

from tests.talent.conftest import eng  # noqa: F401


@pytest.fixture()
def at_eng():
    from app.attrition import source
    from app.attrition.engine import Attrition
    from tests.attrition.conftest import sheet

    return Attrition(source.parse(sheet(), "synthetic")[0], date(2026, 10, 31))
