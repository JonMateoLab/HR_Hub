"""«¿y por qué?» after a total or the headline, on the real close: the bridge by Sub-CG keeps the small accounts (Sub-CG «0»)
as its own line, with the figure the CG-Lead bridge shows (decisión del controller 2026-11-04)."""

from __future__ import annotations

import pytest

from app.lenses import build_page
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def _bridge(eng):
    page = build_page(eng.data.state, "cg-lead", {})
    sec = next(x for x in page.sections if x.id == "bridge")
    return sec.data


def _check(w, eng):
    assert w.meta["outcome"] in OK and w.meta["path"] == "recognizer" and not w.error, w.answer_md
    first = w.answer_md.splitlines()[0]
    assert "por debajo del plan" in first, first
    small = _bridge(eng)["small_accounts"]["display"]
    line = next(x for x in w.answer_md.splitlines() if x.startswith("- pequeñas cuentas"))
    assert small.replace(" k$", "") in line, (small, line)  # the small accounts are a line of their own, not excluded
    assert "Revenue" in w.answer_md and "Sub-CG" in w.answer_md


def test_why_after_the_headline_is_the_revenue_bridge_by_sub_cg(eng):
    r = ask(eng, "¿cómo vamos?")
    n = len(eng.translator.calls)
    w = ask(eng, "¿y por qué?", state=r.meta["state_json"])
    assert len(eng.translator.calls) == n
    _check(w, eng)
    assert "Explico Revenue" in w.answer_md


def test_where_does_the_gap_come_from_after_the_overview_total(eng):
    r = ask(eng, "¿qué me cuentas?", lens="cg-lead")  # the lens overview (a four-measure total)
    w = ask(eng, "¿de dónde viene el gap?", state=r.meta["state_json"])
    _check(w, eng)
