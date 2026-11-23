"""Top Clients: B2B on a tiny base is n/s with its base in the tooltip; an account with nothing says so (R4).

TRACE: REQ FR-06; ADR-0026; fit audit #8
"""

from __future__ import annotations

import pytest

from app.lenses import top_clients as TC
from app.lenses.common import Grp


def _g(revenue: float, b2b: float | None) -> Grp:
    return Grp(labels=("X",), sums={"Revenue": revenue}, kpis={"B2B": b2b})


def test_b2b_significance_needs_base_and_bounded_ratio():
    assert TC._b2b_significant(_g(349.09, 22.2114)) is False  # Grifols: ratio past the bound
    assert TC._b2b_significant(_g(59.86, 2.65)) is False  # FCC: Revenue under the minimum base
    assert TC._b2b_significant(_g(9805.61, 0.5369)) is True
    assert TC._b2b_significant(_g(500.0, None)) is False


def test_inactive_only_when_everything_is_zero():
    assert TC.is_inactive(Grp(labels=("ACS",), sums={}, kpis={})) is True
    assert TC.is_inactive(Grp(labels=("A",), sums={"Missing Revenues": 1.0}, kpis={})) is False


@pytest.mark.data
def test_real_grifols_and_acs(real_client):
    rows = {
        r["label"]: r
        for s in real_client.get("/api/lenses/top-clients").json()["sections"]
        if s["id"] == "accounts"
        for r in s["data"]["rows"]
    }
    g = rows["GRIFOLS S.A."]
    assert g["values"]["b2b"]["value"] is None and "349,09 k$" in g["ns_notes"]["b2b"]
    assert rows["GRUPO ACS"]["inactive_note"] == "sin actividad en Sep"
    assert rows["SONAE GROUP"]["inactive_note"] is None and rows["SONAE GROUP"]["ns_notes"] == {}
