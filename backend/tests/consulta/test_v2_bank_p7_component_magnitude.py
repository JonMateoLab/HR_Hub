"""P7 (bank baseline 2026-10-28, CT-18): the KPI card showed a GILC of «30.045.860,62 %» (base ~0) under a correct text.
The card now applies the same GILC significance rule as the lenses and the text, and the verifier checks the figures
INSIDE components (magnitude), not only the prose.

TRACE: REQ FR-11, FR-13 (TDS §7); config/params.yaml gilc_max_abs, gilc_min_py; bank baseline 2026-10-28 (P7)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import FIX, ask_case, plan_of


def test_baseline_kpi_card_with_an_absurd_gilc_is_rejected():
    comps = FIX["CT-18"]["components"]
    assert "30.045.860,62 %" in str(comps) and FIX["CT-18"]["verified_then"] is True
    reasons = SC.component_magnitude_reasons(comps)
    assert reasons and "30.045.860,62 %" in reasons[0]
    assert SC.check(FIX["CT-18"]["question"], plan_of("CT-18"), FIX["CT-18"]["answer_md"], None, None, comps)


def test_magnitude_on_component_values_covers_cards_tables_and_money():
    ok = [{"type": "kpi", "value": {"value": 1063.08, "unit": "k$", "display": "1.063,08 k$"},
           "vs_lfy": {"pct": {"value": None, "unit": "%", "display": "no significativo"}}}]  # fmt: skip
    assert SC.component_magnitude_reasons(ok) == []
    table = [
        {
            "type": "table",
            "rows": [{"values": {"x": {"value": -2734674.19, "unit": "pp", "display": "−2.734.674,19 pp"}}}],
        }
    ]
    assert SC.component_magnitude_reasons(table)
    money = [{"type": "kpi", "value": {"value": 99000.0, "unit": "k$", "display": "99.000,00 k$"}}]
    assert SC.component_magnitude_reasons(money, {"k$": 70000.0}) and not SC.component_magnitude_reasons(
        money, {"k$": 100000.0}
    )
    chart = [{"type": "chart", "series": [{"points": [{"label": "A", "value": 1e9}]}]}]
    assert SC.component_magnitude_reasons(chart) == []  # chart points carry no unit of their own


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_kpi_card_gilc_is_no_significativo_on_a_tiny_base(access):
    comp = access.tools.call("make_kpi", metric="Sales", filters={"Sub-CG": "0"})["component"]
    assert comp["vs_lfy"]["pct"] == {"value": None, "unit": "%", "display": "no significativo"}
    assert comp["vs_lfy"]["abs"]["unit"] == "k€"  # the k€ move itself stays (an engine figure)
    assert SC.component_magnitude_reasons([comp]) == []


@pytest.mark.data
def test_kpi_card_gilc_is_still_shown_when_significant(access):
    comp = access.tools.call("make_kpi", metric="Revenue", filters=None)["component"]
    assert comp["vs_lfy"]["pct"]["unit"] == "%" and comp["vs_lfy"]["pct"]["value"] is not None
    assert comp["vs_lfy"]["pct"]["display"] == "0,83 %"


@pytest.mark.data
def test_ct18_end_to_end_the_card_carries_no_absurd_figure(access, tmp_path):
    res, _ = ask_case("CT-18", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert "30.045.860" not in str(res.components) and "no significativo" in str(res.components)
