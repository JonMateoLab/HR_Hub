"""WP-B: coherence of measure patches (the order follows the measure the user now asks about)."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import load_catalog, parse_turn_plan
from app.agents.consulta.v4.qpl.patch import apply_patch
from tests.consulta.v4.state.helpers import (
    state_with_ranking,
)

CAT = load_catalog()


def patch(*ops):
    return parse_turn_plan({"type": "patch", "ops": list(ops)})


def test_set_measures_on_a_ranking_repoints_the_order_to_what_is_shown():
    st = state_with_ranking()
    out = apply_patch(
        st.focus.query, patch({"op": "set_measures", "measures": [{"key": "Sales"}]}), state=st, catalog=CAT
    )
    assert out.steps[0].order.by.key == "Sales"
