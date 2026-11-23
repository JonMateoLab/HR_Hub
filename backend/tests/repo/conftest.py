"""Fixtures for repository tests: SYNTHETIC loads in a temp SQLite + Parquet pair (never real data)."""

from __future__ import annotations

import pytest

from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from app.repo.sqlite import SqliteRepository
from tests.synthetic import base_row, make_raw_book1, synthetic_rows


def synthetic_load(extra: list[dict] | None = None, seed: int = 7, sha: str = "ab" * 32):
    rows = synthetic_rows(seed, 80) + (extra or [])
    return build_load(make_raw_book1(rows), sha, "synthetic.xlsx")


@pytest.fixture
def load():
    extra = [
        base_row(**{"Sub-CG": None, "Sales": 5.0, "Revenue": 7.0}),
        base_row(**{"B": "Missing Revenues", "Missing Revenues": 11.0, "Missing CCI": 3.0, "Sub-CG": "AAA"}),
        base_row(**{"B": "EAC", "CTD Rev": 13.0, "EAC Rev": 17.0, "Sub-CG": "BBB"}),
        base_row(**{"Sub-CG": "x'); DROP TABLE fact;--", "Sales": 1.0}),
        base_row(**{"Segment": "MM-PRD", "MM-Cluster": "Consumer ", "Sales": 4.0, "Portfolio": "PTF.A"}),
        base_row(**{"Segment": "MM-PRD", "MM-Cluster": "consumer", "Sales": 8.0}),
    ]
    return synthetic_load(extra)


@pytest.fixture
def repos(tmp_path, load):
    sq = SqliteRepository(tmp_path / "spp.sqlite")
    pq = ParquetRepository(tmp_path / "loads")
    sq.save_load(load)
    pq.save_load(load)
    return sq, pq
