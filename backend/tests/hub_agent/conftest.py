"""One portal over synthetic data, for the whole package: no real file, no network, no model.

Same fixtures the semantic gate uses (`tests/hr_semantic/test_queries_bind.py`), so a figure the agent produces
and a figure the screen produces come from exactly the same engine state and can be compared value for value.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.attrition import source as at_source
from app.attrition.engine import Attrition
from app.cargable.api import create_app
from app.cargable.ingest import build_load
from app.cargable.repo import CargableRepository
from app.talent.engine import Talent
from tests.attrition.conftest import sheet as at_sheet
from tests.cargable.synthetic_detalle import make_raw
from tests.hcplan.conftest import synthetic_plan
from tests.talent.conftest import CANDS, DEMAND, REPORT, cands, frame, reqs


class _Stub:
    """A store whose `get()` hands back the synthetic engine (the API only ever calls `get`)."""

    def __init__(self, obj: Any):
        self._o = obj

    def get(self) -> Any:
        return self._o


@pytest.fixture(scope="package")
def client(tmp_path_factory) -> TestClient:
    repo = CargableRepository(tmp_path_factory.mktemp("hub-loads"))
    repo.save_load(build_load(make_raw(), "0" * 64, "synthetic.xlsx"))
    attrition = Attrition(at_source.parse(at_sheet(), "synthetic")[0], date(2026, 10, 31))
    talent = Talent({"2026-10": frame(reqs(DEMAND) + cands(CANDS))}, {"2026-10": REPORT})
    return TestClient(
        create_app(
            repo=repo,
            hcplan=_Stub(synthetic_plan()),
            talent=_Stub(talent),
            attrition=_Stub(attrition),
        )
    )
