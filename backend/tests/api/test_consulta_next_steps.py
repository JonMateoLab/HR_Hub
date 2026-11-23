"""UX S6 (chips), S7 (alternatives) and S8 (correction): unit tests of the deterministic builders, the pass-rate
filter, and the /api/ask + reload contract. SYNTHETIC: invented plans, no real data.
TRACE: CONVERSATION-UX-REVIEW §3.3-§3.5"""

from __future__ import annotations

import re

import pytest

from app.consulta import actions as ACT
from app.consulta import next_steps as NS
from app.consulta import runner


def _plan(intent="valor", metrics=("Revenue",), filters=None, group_by=None, **kw):
    return {
        "intent": intent, "metrics": list(metrics), "perimeter": {"filters": filters or {}},
        "group_by": group_by, **kw,
    }  # fmt: skip


def ids(chips):
    return [c["id"] for c in chips]


# ---------------------------------------------------------------------------------------------- pass-rate filter
def test_table_carries_the_measured_rates_and_threshold():
    assert NS.MIN_PASS == 80.0
    assert NS.PASS_RATE["v3"]["format"] < NS.MIN_PASS and NS.PASS_RATE["v2"]["why"] < NS.MIN_PASS


def test_category_ok_always_uses_the_v3_row_and_unmeasured_is_off():
    """ADR-0041: one engine, so the engine argument no longer picks a row."""
    assert not NS.category_ok("v2", "rollup") and not NS.category_ok("v3", "rollup")  # 14.3
    assert NS.category_ok("v3", "exclude") and NS.category_ok("v2", "exclude")  # 83.3
    assert not NS.category_ok("v3", "never-measured")
    assert NS.category_ok("v3", "format", {"v3": {"format": 80.0}})  # boundary and override


def test_a_weak_follow_up_type_is_never_suggested_until_measured_again():
    from app.agents.consulta.v4.qpl.schema import MeasureSpec, Query, Step

    q = Query(steps=(Step(id="s1", output="ranking", measures=(MeasureSpec(key="Revenue"),)),))
    assert "as_chart" not in ids(NS.v3_chips(q, has_chart=False))  # format 33.3 %
    better = {"v3": {**NS.PASS_RATE["v3"], "format": 90.0}}
    assert "as_chart" in ids(NS.v3_chips(q, has_chart=False, table=better))
    assert "as_chart" not in ids(NS.v3_chips(q, has_chart=True, table=better))


# ---------------------------------------------------------------------------------------------- shapes
def test_v3_total_value_offers_plan_comparison_and_exclusion():
    from app.agents.consulta.v4.qpl.schema import MeasureSpec, Query, Step

    q = Query(steps=(Step(id="s1", output="valor", measures=(MeasureSpec(key="Revenue"),)),))
    got = ids(NS.v3_chips(q, has_chart=False))
    assert got[0] == "by_subcg" and {"vs_plan", "vs_lfy", "metric_swap", "no_small"} >= set(got) - {
        "by_subcg"
    }
    assert "total" not in got  # nothing narrower than the total to roll up from


def test_ranking_table_offers_metric_swap_and_no_drill():
    got = ids(NS.v2_chips(_plan("ranking_desviacion", group_by=["Cliente"]), has_chart=False))
    assert "metric_swap" in got and not {"by_subcg", "by_cliente"} & set(got)


def test_swap_goes_to_the_other_measure_and_skips_ratios():
    by = {c["id"]: c for c in NS.v2_chips(_plan(metrics=("Sales",)), has_chart=False)}
    assert by["metric_swap"]["label"] == "¿Y en Revenue?"
    assert "metric_swap" not in ids(NS.v2_chips(_plan(metrics=("CCI%",)), has_chart=False))


def test_no_chips_for_non_data_or_empty_or_condition_lists():
    assert NS.v2_chips(_plan("alertas"), has_chart=False) == []
    assert NS.v2_chips(None, has_chart=False) == []
    assert NS.v3_chips(None, has_chart=False) == []
    cond = _plan(condition={"metric": "Revenue", "op": "<", "value": 0.0})
    assert not {"by_subcg", "no_small"} & set(ids(NS.v2_chips(cond, has_chart=False)))


def test_chips_are_capped_and_never_carry_a_figure():
    allgood = {e: {k: 100.0 for k in NS.PASS_RATE[e]} for e in NS.PASS_RATE}
    chips = NS.next_steps(
        "v2",
        [
            {"kind": "measure", "label": "Revenue"},
            {"kind": "perimeter", "label": "Sub-CG = PORTUGAL", "dim": "Sub-CG"},
        ],
        shape="value", table=allgood,
    )  # fmt: skip
    assert 1 <= len(chips) <= NS.MAX_CHIPS
    assert all(not re.search(r"\d", c["label"] + c["question"]) for c in chips)
    # a template that would print a digit is dropped, not shown
    assert (
        NS.next_steps("v2", [{"kind": "measure", "label": "Revenue"}], shape="value", table={"v2": {}}) == []
    )


# ---------------------------------------------------------------------------------------------- S7
NOTE = "*Portugal como Sub-CG; por país (Country/Location) sería −25,41 k$ en Revenue B/(W) Plan.*"


def test_v2_alternative_comes_from_plan_and_note_presence_only():
    alts = ACT.v2_alternatives(_plan(filters={"Sub-CG": "PORTUGAL"}), f"Respuesta\n\n{NOTE}")
    assert alts == [
        {
            "label": "Ver Portugal por país (Country/Location)",
            "question": "Revenue de Portugal como país (Country/Location), no como Sub-CG",
        }
    ]
    assert not re.search(
        r"\d", alts[0]["label"] + alts[0]["question"]
    )  # the figure of the note is never copied
    assert ACT.v2_alternatives(_plan(filters={"Sub-CG": "PORTUGAL"}), "sin nota") == []
    assert ACT.v2_alternatives(_plan(), NOTE) == []  # no Sub-CG value in the plan: stays a text note


def test_v3_alternative_from_the_leo_como_assumption():
    items = [{"kind": "measure", "label": "Revenue"}]
    got = ACT.v3_alternatives(
        ["Leo «Transportation» como Cluster; en MM-Cluster sería otra cifra.", "Asumo Revenue."], items
    )
    assert got == [
        {
            "label": "Ver Transportation como MM-Cluster",
            "question": "Revenue de Transportation como MM-Cluster",
        }
    ]
    assert ACT.v3_alternatives(["Asumo Revenue."], items) == [] and ACT.v3_alternatives(None, items) == []


# ---------------------------------------------------------------------------------------------- S8
@pytest.mark.parametrize(
    ("q", "yes"),
    [
        ("no, por país", True), ("No, me refería a Sales", True), ("me refería a Sales", True),
        ("mejor por cliente", True), ("en vez de Revenue, Sales", True),
        ("nope", False), ("Norte de España", False), ("¿no hay más?", False), ("¿y en Sales?", False),
    ],
)  # fmt: skip
def test_correction_detection(q, yes):
    assert ACT.is_correction(q) is yes


def test_correction_needs_something_changed():
    cu = {
        "changed": [{"label": "Sales", "was": "Revenue"}],
        "inherited": [{"label": "Sub-CG = PORTUGAL"}], "dropped": [],
    }  # fmt: skip
    assert ACT.correction("no, me refería a Sales", cu) == {
        "replaced": [{"label": "Sales", "was": "Revenue"}],
        "kept": ["Sub-CG = PORTUGAL"],
    }
    assert ACT.correction("¿y en Sales?", cu) is None  # not phrased as a correction
    assert ACT.correction("no, Sales", {**cu, "changed": []}) is None  # nothing changed: no acknowledgement
    assert ACT.correction("no, Sales", None) is None


# ---------------------------------------------------------------------------------------------- API + reload
@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")
    monkeypatch.setattr(runner, "LOG_PATH", tmp_path / "consulta.jsonl")


def test_ask_returns_chips_from_the_v3_core_and_reload_is_identical(synthetic_client, monkeypatch):
    from app.agents.consulta.v4 import pipeline
    from tests.api.test_consulta_context import _v3_fake

    monkeypatch.setattr(pipeline, "answer_v3", _v3_fake([]))
    b = synthetic_client.post("/api/ask", json={"question": "revenue portugal"}).json()
    t = synthetic_client.get(f"/api/conversations/{b['conversation_id']}").json()["turns"][0]
    assert t.get("next_steps") == b.get("next_steps") and t.get("alternatives") == b.get("alternatives")
