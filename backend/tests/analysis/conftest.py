"""Hand-built AggregateResults (no engine): the analyzer and the visual policy are pure functions of them.

TRACE: ADR-0025
"""

from __future__ import annotations

import pytest

from app.analysis.contracts import AggregateRequest, AggregateResult, AggregateRow, Plan
from app.analysis.evidence import FactBook
from app.analysis.requester import Gathered


def result(metrics, rows, total, *, group_by=("Sub-CG",), units=None, filters=None, order="desc"):
    req = AggregateRequest(metrics=list(metrics), filters=filters or {}, group_by=list(group_by), order=order)
    return AggregateResult(
        request=req,
        request_hash=req.hash(),
        load_id="L1",
        period="Sep FY27",
        units=units or dict.fromkeys(metrics, "k$"),
        total=total,
        rows=[AggregateRow(group={group_by[0]: g}, values=v) for g, v in rows],
        rows_total=len(rows),
        row_count=10,
    )


def gathered(plan: Plan, res: AggregateResult, **side) -> Gathered:
    g = Gathered(plan=plan, book=FactBook("L1"), results={"main": res}, side=side)
    g.group_dim = res.request.group_by[0] if res.request.group_by else None
    return g


@pytest.fixture()
def bridge_result():
    # gap -100 = small accounts -70 + performance -30 (LS -50, CGS +40, TRV -20)
    rows = [
        ("0", {"Revenue": 10.0, "Revenue Plan": 80.0, "Revenue B/(W) Plan": -70.0}),
        ("LS", {"Revenue": 50.0, "Revenue Plan": 100.0, "Revenue B/(W) Plan": -50.0}),
        ("CGS", {"Revenue": 140.0, "Revenue Plan": 100.0, "Revenue B/(W) Plan": 40.0}),
        ("TRV", {"Revenue": 30.0, "Revenue Plan": 50.0, "Revenue B/(W) Plan": -20.0}),
    ]
    tot = {"Revenue": 230.0, "Revenue Plan": 330.0, "Revenue B/(W) Plan": -100.0}
    return result(["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], rows, tot, order="asc")
