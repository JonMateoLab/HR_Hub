"""g14 (4): Responsable block with a POSITIVE gap. The block gap and the contributions are signed ("+" shown), and a
client's share follows sign(client gap) x sign(block gap): a gap-positive client in a positive block shows "+", a client
dragging the block down shows "−". SYNTHETIC rows (invented), `-m "not data"`.

TRACE: review 2026-10-27 g14 (4); REQ FR-06
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.lenses.conftest import _no_real_claude, synthetic_book1_rows  # noqa: F401
from tests.synthetic import make_raw_book1


@pytest.fixture()
def mixed_positive_block(tmp_path):
    rows = synthetic_book1_rows()
    for r in rows:  # I&S (block JC): CLIENT-A +25, CLIENT-B -10 -> block +15
        if (
            r.get("Sub-CG") == "I&S"
            and r.get("Master Client Level 1 Name") == "CLIENT-B"
            and r.get("Revenue")
        ):
            r["Revenue"] = 215.0
            r["Revenue B/(W) Plan"] = -10.0
    load = build_load(make_raw_book1(rows), "cd" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    state = AppState(
        repo=repo, auto_book1=None, reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite", conversations_db=tmp_path / "c.sqlite",
    )  # fmt: skip
    with TestClient(create_app(state, autoload=False)) as c:
        yield c


def test_positive_block_gap_and_shares_are_signed(mixed_positive_block):
    p = mixed_positive_block.get("/api/lenses/responsable?block=JC").json()
    d = next(s for s in p["sections"] if s["id"] == "my_clients")["data"]
    assert d["total_gap"]["value"] == 15.0 and d["total_gap"]["display"] == "+15,00 k$"
    by = {r["label"]: r for r in d["rows"]}
    assert (
        by["CLIENT-A"]["gap"]["display"] == "+25,00 k$"
        and by["CLIENT-A"]["contribution"]["display"] == "+166,67 %"
    )
    assert (
        by["CLIENT-B"]["gap"]["display"] == "−10,00 k$"
        and by["CLIENT-B"]["contribution"]["display"] == "−66,67 %"
    )
    for r in d["rows"]:  # sign(share) == sign(client gap) x sign(block gap)
        assert (r["contribution"]["value"] > 0) == ((r["gap"]["value"] > 0) == (d["total_gap"]["value"] > 0))
    assert sum(r["contribution"]["value"] for r in d["rows"]) == pytest.approx(100.0, abs=0.01)
