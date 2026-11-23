"""B2B is book to bill: a NUMBER with 2 decimals (0,45), never a percentage and never «x» (controller 2026-11-16, ISSUE-181).

ONE rule keyed on the measure kind `multiple` (catalog `keys: [B2B]`): the display unit of B2B (and B2B Plan) is «x», which
shows the plain figure; its deviation vs plan is the difference of two numbers («−0,12»). Backlog Months stays as is.

TRACE: REQ FR-06; K-054; ISSUE-102 (amended), ISSUE-181
"""

from __future__ import annotations

import re

import pytest

from app.agents.consulta import catalog as C
from app.lenses import cg_lead as CG
from app.lenses import signals as SG
from app.lenses import top_clients as TC
from app.lenses.common import Grp, v

NUMBER = re.compile(r"^−?\d{1,3}(\.\d{3})*,\d{2}$")  # «0,45», «−0,12», «1.234,50»: no unit, 2 decimals, es-ES


def test_the_multiple_kind_decides_the_display_unit():
    assert C.display_unit("B2B") == "x" and C.display_unit("B2B Plan") == "x"
    assert C.display_unit("CCI%") == "ratio" and C.display_unit("Revenue") == "k$"
    assert C.display_unit("Backlog Months", "months") == "months"  # a multiple too, but not a ratio: stays as is


@pytest.mark.parametrize("raw,shown", [(0.4512, "0,45"), (1.05, "1,05"), (-0.12, "−0,12"), (22.2114, "22,21"), (0.0, "0,00")])
def test_value_obj_of_a_multiple_is_the_plain_number(raw, shown):
    o = C.value_obj(raw, "x")
    assert o["display"] == shown and o["value"] == round(raw, 2) and "%" not in o["display"]
    assert v(raw, "x")["display"] == shown


def test_percentages_are_untouched():
    assert C.value_obj(0.4512, "ratio")["display"] == "45,12 %"


def test_the_heatmap_b2b_column_has_no_percent_unit():
    col = next(c for c in CG.HEAT_COLS if c.key == "b2b")
    assert "%" not in col.unit and col.unit == ""


def test_the_weak_book_legend_reads_a_number():
    """«Cartera débil»: B2B < 0,50 (the YAML threshold is 0.5), never «50 %»."""
    from app.lenses.cg_lead import weak_book_legend

    text = weak_book_legend()
    assert "B2B < 0,50" in text and "50 %" not in text


def test_the_signal_reads_b2b_as_a_number():
    hits = SG.evaluate("account", {**{m: None for m in SG.METRIC_UNITS}, "b2b": 0.4, "backlog_months": 5.0})
    (h,) = hits
    assert "B2B 0,40" in h.reason and "%" not in h.reason.split("backlog")[0], h.reason
    assert SG.display("b2b", 0.4) == "0,40"


def test_top_clients_b2b_column_and_ns_note_are_numbers():
    assert next(c for c in TC.COLUMNS if c["key"] == "b2b")["unit"] == ""
    g = Grp(labels=("GRIFOLS",), sums={"Revenue": 349.09}, kpis={"B2B": 22.2114})
    vals = {"b2b": {"value": None}, "rev_vs_plan_pct": {"value": 1}, "cci_vs_plan_pp": {"value": 1},
            "sales_vs_plan_pct": {"value": 1}, "gilc": {"value": 1}}  # fmt: skip
    note = TC.ns_notes(g, True, vals)
    assert "22,21" in note["b2b"] and "%" not in note["b2b"] and "2.221,14" not in note["b2b"], note


def _no_b2b_percent(cells):
    for d in cells:
        assert "%" not in d["display"] and "x" not in d["display"], d


def test_synthetic_pages_show_b2b_as_a_number(synthetic_client):
    page = synthetic_client.get("/api/lenses/cg-lead").json()
    heat = next(s for s in page["sections"] if s["kind"] == "heatmap")["data"]
    assert "%" not in next(c for c in heat["columns"] if c["key"] == "b2b")["unit"]
    cells = [r["cells"]["b2b"]["value"] for r in heat["rows"] if r["cells"].get("b2b")]
    assert cells
    _no_b2b_percent([c for c in cells if c["value"] is not None])
    tc = next(s for s in synthetic_client.get("/api/lenses/top-clients").json()["sections"] if s["id"] == "accounts")
    vals = [r["values"]["b2b"] for r in tc["data"]["rows"] if r["values"]["b2b"]["value"] is not None]
    _no_b2b_percent(vals)


@pytest.mark.data
def test_real_close_b2b_is_0_45_not_a_percentage(real_client):
    page = real_client.get("/api/lenses/cg-lead").json()
    heat = next(s for s in page["sections"] if s["kind"] == "heatmap")["data"]
    d = heat["total"]["cells"]["b2b"]["value"]["display"]
    assert d == "0,45", d
    for r in heat["rows"]:
        x = r["cells"]["b2b"]["value"]
        if x["value"] is not None:
            assert NUMBER.match(x["display"]), x
    tc = next(s for s in real_client.get("/api/lenses/top-clients").json()["sections"] if s["id"] == "accounts")
    for r in tc["data"]["rows"]:
        x = r["values"]["b2b"]
        if x["value"] is not None:
            assert NUMBER.match(x["display"]), x
    g = next(r for r in tc["data"]["rows"] if r["label"] == "GRIFOLS S.A.")
    assert "22,21" in g["ns_notes"]["b2b"] and "%" not in g["ns_notes"]["b2b"], g["ns_notes"]
