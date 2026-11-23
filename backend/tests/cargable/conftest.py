"""Fixtures for the chargeability tests. Real-data fixtures skip with an explicit reason when the source is missing.

The reference report (email HTML) is the 15/11/2026 cut, so the figure-by-figure tests are tied to ``..._261115.xlsx``;
the history tests use whatever cuts are present (at least two).
"""

from __future__ import annotations

import pytest

from app.cargable.ingest import CargableLoad, build_load, ingest_detalle
from app.cargable.paths import SOURCES_DIR, find_detalles
from app.cargable.repo import CargableRepository, StoredLoad
from tests.cargable.synthetic_detalle import DATE, make_raw

REFERENCE_CUT = "261115"  # the cut the official HTML reports on


def stored(load: CargableLoad) -> StoredLoad:
    return StoredLoad(load.load_id, load.fact, load.goals, load.manifest, load.dq)


@pytest.fixture()
def syn() -> StoredLoad:
    return stored(build_load(make_raw(), "0" * 64, "synthetic.xlsx"))


@pytest.fixture()
def syn_repo(tmp_path) -> CargableRepository:
    repo = CargableRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw(), "0" * 64, "synthetic.xlsx"))
    return repo


@pytest.fixture()
def syn_two_cuts(tmp_path) -> CargableRepository:
    """Two synthetic cuts saved NEWEST FIRST on purpose: ordering must come from the date, not from the save order."""
    repo = CargableRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw(), "a" * 64, "synthetic_261115.xlsx"))
    older = make_raw(date=DATE.replace(month=10, day=31), chg_scale=0.9)
    repo.save_load(build_load(older, "b" * 64, "synthetic_261030.xlsx"))
    return repo


@pytest.fixture(scope="session")
def real_load() -> CargableLoad:
    """The 15/11 cut (the one the HTML reports on)."""
    match = [p for p in find_detalles() if p.name.endswith(f"{REFERENCE_CUT}.xlsx")]
    if not match:
        pytest.skip(f"SKIPPED (not passed): confidential cut {REFERENCE_CUT} not found in {SOURCES_DIR}")
    return ingest_detalle(match[0])


@pytest.fixture(scope="session")
def real_stored(real_load) -> StoredLoad:
    return stored(real_load)


@pytest.fixture()
def real_repo(real_load, tmp_path) -> CargableRepository:
    repo = CargableRepository(tmp_path / "loads")
    repo.save_load(real_load)
    return repo


@pytest.fixture(scope="session")
def real_cuts() -> list[CargableLoad]:
    """Every cut present in the sources folder (history tests need at least two)."""
    paths = find_detalles()
    if len(paths) < 2:
        pytest.skip(f"SKIPPED (not passed): fewer than two cuts in {SOURCES_DIR}")
    return [ingest_detalle(p) for p in paths]


@pytest.fixture()
def real_cuts_repo(real_cuts, tmp_path) -> CargableRepository:
    repo = CargableRepository(tmp_path / "loads")
    for load in real_cuts:
        repo.save_load(load)
    return repo
