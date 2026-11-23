"""A detail table shows the analyzer's groups, not make_table's own top-N of every group in the perimeter.

«¿y en Portugal?» → «y por cuenta en Portugal?» (2026-10-30): the analyzer counted the 31 clients with P&L rows,
make_table ranked all 35 (EAC-only clients included) and cut at 31, so a client with a −80,37 k$ plan gap was
dropped, an empty one kept, and the verifier rightly hid the answer.

TRACE: REQ FR-13 (TDS §7); ADR-0025
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.components import ToolsComponentFactory
from tests.consulta.v2_bank import ask


def _row(path: str) -> dict:
    return {"label": path, "path": path, "values": {}, "drill_link": None}


def test_the_table_keeps_the_analyzer_groups_in_its_order():
    comp = {"id": "tb_x", "type": "table", "rows": [_row(p) for p in ["A", "B", "EMPTY", "C"]], "rows_total": 4,
            "source": {"tool": "make_table"}}  # fmt: skip
    res = SimpleNamespace(
        request=SimpleNamespace(group_by=["Client"]),
        rows=[SimpleNamespace(group={"Client": g}) for g in ["A", "C", "B"]],
        rows_total=3,
    )
    out = ToolsComponentFactory._as_analyzed(comp, res)
    assert [r["path"] for r in out["rows"]] == ["A", "C", "B"]
    assert out["rows_total"] == 3 and out["id"] != "tb_x"


def test_a_group_the_table_lacks_stays_counted():
    comp = {"id": "tb_x", "type": "table", "rows": [_row("A")], "rows_total": 1, "source": {}}
    res = SimpleNamespace(
        request=SimpleNamespace(group_by=["Client"]),
        rows=[SimpleNamespace(group={"Client": g}) for g in ["A", "B"]],
        rows_total=2,
    )
    out = ToolsComponentFactory._as_analyzed(comp, res)
    assert (
        len(out["rows"]) == 1 and out["rows_total"] == 2
    )  # the truncation check then hides it: never silent


PLAN = {
    "intent": "detalle",
    "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
    "perimeter": {"filters": {"Sub-CG": "PORTUGAL"}},
    "group_by": ["Master Client Level 1 Name"],
}


def test_a_label_with_a_trailing_space_still_matches():
    comp = {
        "id": "tb_x",
        "type": "table",
        "rows": [_row("Consumer"), _row("OEMs")],
        "rows_total": 2,
        "source": {},
    }
    res = SimpleNamespace(
        request=SimpleNamespace(group_by=["MM-Cluster"]),
        rows=[SimpleNamespace(group={"MM-Cluster": g}) for g in ["OEMs", "Consumer "]],
        rows_total=2,
    )
    assert [r["path"] for r in ToolsComponentFactory._as_analyzed(comp, res)["rows"]] == ["OEMs", "Consumer"]


@pytest.mark.data
def test_by_client_in_a_sub_cg_is_verified_and_complete(real_tools, tmp_path):
    res, _ = ask(
        "Revenue por cliente en Portugal frente al plan", EngineDataAccess(real_tools), tmp_path, PLAN
    )
    assert res.error is None and res.verified, res.meta.get("unverified_reasons")
    tb = next(c for c in res.components if c["type"] == "table")
    assert len(tb["rows"]) == tb["rows_total"]
    vals = [
        (row["values"]["Revenue"]["value"], row["values"]["Revenue B/(W) Plan"]["value"])
        for row in tb["rows"]
    ]
    assert any(
        rev == 0 and (gap or 0) < 0 for rev, gap in vals
    )  # the no-Revenue client with a plan gap is listed
