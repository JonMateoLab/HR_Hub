"""El escalafón contra los cortes reales: los seis grupos son los que dice ``LEVEL_ORDER``, y salen en ese orden.

Si el extracto trajera un grupo nuevo (o cambiara un nombre), este test lo dice en vez de dejarlo colarse al final de la
lista sin que nadie se entere.
"""

from __future__ import annotations

import pytest

from app.cargable import views
from app.cargable.ingest import LEVEL_ORDER, MGMT_LEVEL_TOP, value_rank
from app.cargable.repo import StoredLoad

pytestmark = pytest.mark.data


def test_the_real_cut_has_exactly_the_six_groups_of_the_ladder(real_stored: StoredLoad) -> None:
    assert set(real_stored.fact["level"].dropna().unique()) == set(LEVEL_ORDER)


def test_every_real_mgmt_level_has_a_place_in_the_ladder(real_stored: StoredLoad) -> None:
    """Ninguno cae al final: o es Senior MD / MD, o trae su CL en el nombre («11-Analyst»)."""
    values = sorted(set(real_stored.fact["mgmt_level"].dropna().unique()))
    assert values, "el Management Level ya viene relleno en los cortes actuales"
    sin_sitio = [v for v in values if v not in MGMT_LEVEL_TOP and value_rank("mgmt_level", v) == 99]
    assert sin_sitio == [], f"valores sin sitio en el escalafon: {sin_sitio}"


def test_the_fine_detail_now_covers_everyone(real_stored: StoredLoad) -> None:
    """El Management Level empezo llegando solo para Accenture Leadership (1,9 % del FTE); hoy llega para todos."""
    f = real_stored.fact[real_stored.fact["period_type"] == "PTD"]
    covered = float(f.loc[f["mgmt_level"].notna(), "fte"].sum()) / float(f["fte"].sum())
    assert covered > 0.99


@pytest.mark.parametrize("period", ["PTD", "QTD"])
def test_the_level_view_comes_in_ladder_order(real_stored: StoredLoad, period: str) -> None:
    rows = views.by_level(real_stored, period)["rows"]
    assert [r["label"] for r in rows] == list(LEVEL_ORDER)
    by_size = sorted(rows, key=lambda r: -(r["fte"] or 0))
    assert [r["label"] for r in by_size] != list(LEVEL_ORDER), "por tamaño el orden sería otro: Analyst arriba"


def test_the_management_level_cut_comes_in_ladder_order(real_stored: StoredLoad) -> None:
    rows = views.by_dimension(real_stored, "PTD", "mgmt_level")["rows"]
    labels = [r["label"] for r in rows]
    assert labels[:2] == list(MGMT_LEVEL_TOP), "arriba los dos que no traen numero"
    assert labels == sorted(labels, key=lambda v: value_rank("mgmt_level", v))
    assert labels[-1].startswith(("12-", "13-")), "abajo el CL mas bajo del corte"
