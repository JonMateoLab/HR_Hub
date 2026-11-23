"""True-but-odd answers on the REAL load (design 18 §8.5): every case must be `verified`, never `failed`.

The figures come from the engine (`compute_kpis` over `repo.aggregate`), never typed; the questions live in
fixtures/odd_but_true.yaml. Ranking cases are annotated by VC-11 from the observed sibling range, never rejected.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from app.agents.consulta.catalog import value_obj
from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.verify import verify
from app.agents.consulta.v4.verify._contract import Range
from app.engine.kpis import KPI_BY_KEY, compute_kpis
from app.semantic.request import coerce_request
from tests.consulta.v4.verify._fakes import CAT, FOOTER, Env, Fact, Row, StepRes, query, step

pytestmark = pytest.mark.data
CLIENT = "Master Client Level 1 Name"
CASES = yaml.safe_load(
    (Path(__file__).parent / "fixtures" / "odd_but_true.yaml").read_text(encoding="utf-8")
)["cases"]


@pytest.fixture(scope="module")
def client_values(real_repo):
    """measure -> {client: raw engine value}, from the load."""

    def get(measure):
        cols = sorted(KPI_BY_KEY[measure].inputs)
        rows = real_repo.aggregate(coerce_request({"measures": cols, "group_by": [CLIENT]}))
        return {
            r[CLIENT]: v
            for r in rows
            if r[CLIENT]
            and (v := compute_kpis({c: (r[c] or 0.0) for c in cols}, [measure])[measure]) is not None
        }

    cache: dict[str, dict[str, float]] = {}
    return lambda m: cache.setdefault(m, get(m))


class SiblingRanges:
    """VC-11's provider on real data: range among the clients of the load, in the display scale of the facts."""

    def __init__(self, display_values):
        v = np.array(display_values)
        self._rg = Range(
            float(v.min()), float(v.max()), float(np.percentile(v, 1)), float(np.percentile(v, 99)), len(v)
        )

    def range_of(self, measure, level):
        return self._rg


def _fact(fid, label, measure, raw):
    unit = CAT.measure_unit(measure)
    o = value_obj(raw, unit)
    return Fact(fid, label, measure, o["value"], o["unit"], o["display"])


def _scenario(case, vals):
    m = case["measure"]
    if case["mode"] == "entity":
        label = case["client"]
        f = _fact("f1", label, m, vals[label])
        plan = query(
            step(measures=[{"key": m}], perimeter={"op": "filter", "dim": CLIENT, "values": [label]})
        )
        ctx = ValidationContext(level="bound", provenance=frozenset({f"filter:{CLIENT}={label}"}))
        md = f"**{label}**: {m} cerró **{f.display}**.\n\n{FOOTER}"
        return Env(plan=plan, ctx=ctx, facts=(f,), answer_md=md), f
    ordered = sorted(vals.items(), key=lambda kv: kv[1], reverse=(case["extreme"] == "max"))
    label, raw = ordered[0]
    f = _fact("f1", label, m, raw)
    sibs = [_fact("x", k, m, x).value for k, x in vals.items()]
    plan = query(
        step(output="ranking", measures=[{"key": m}], group_by=[{"kind": "dim", "name": CLIENT}], limit=1)
    )
    sr = StepRes(
        output="ranking", facts=(f,), rows=(Row(label, {m: raw}),), rows_total=len(vals), order_key=m,
        order_dir="desc" if case["extreme"] == "max" else "asc",
    )  # fmt: skip
    md = f"**{label}** lidera con **{f.display}**.\n\n{FOOTER}"
    env = Env(plan=plan, facts=(f,), steps=(sr,), answer_md=md, ranges=SiblingRanges(sibs))
    env.ctx = ValidationContext(level="bound", provenance=frozenset())
    return env, f


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_odd_but_true_is_verified_never_failed(case, client_values):
    env, fact = _scenario(case, client_values(case["measure"]))
    v = verify(env.input())
    assert v.outcome == "verified", (
        case["id"],
        fact.display,
        [(f.check, f.code, f.message_es) for f in v.failures],
    )
    assert v.show_figures and not v.bug
    if case["mode"] == "ranking" and fact.value is not None:
        rg = env.ranges._rg
        outside = not (rg.p01 <= fact.value <= rg.p99)
        assert (v.checks["VC-11"] == "annotated") == outside
        if outside:
            assert any("atípico" in c for c in v.caveats_to_add)


def test_the_designed_odd_values_are_really_in_the_load(client_values):
    """The reason these cases exist: B2B ~2.221,14 %, a CCI% < 0 for Ferrovial and Gestamp, tiny-base GILC."""
    b2b = client_values("B2B")
    assert value_obj(b2b["GRIFOLS S.A."], "ratio")["display"].startswith("2.221,14")
    cci = client_values("CCI%")
    assert cci["GRUPO FERROVIAL, S.A"] < 0 and cci["CORPORACION GESTAMP"] < 0
    assert min(client_values("Rev GILC%").values()) < -1000
