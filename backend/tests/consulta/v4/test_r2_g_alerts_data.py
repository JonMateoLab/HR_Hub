"""ISSUE-082 on the real Sep FY27 close: the answer to «las 3 alertas de Revenue más grandes» lists the 3 alerts
(severity, rule, perimeter, owner, amount) and every figure is the alerts API's for the same rule."""

from __future__ import annotations

import shutil

import pytest

from tests.consulta.v4.e2e_support import ask, make_engine, q1, s

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def eng(real_tools):
    from app.paths import REPORTS_DIR
    from tests.consulta.v4.e2e_support import data_access

    d = data_access(real_tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPORTS_DIR / "reconciliation.json", d.state.reports_dir / "reconciliation.json")
    eng = make_engine(d)
    eng._data = d  # noqa: SLF001 (test handle)
    return eng


def _api_rule_alerts(d, rule):
    from app.agents.consulta.v4.meta.sources import _Request, _rule_id
    from app.api.routers import views

    page = views.alerts(_Request(d.state), None, None, {}, d.state.current())
    return [a for a in page.alerts if _rule_id(a) == rule]


def test_the_3_biggest_revenue_alerts_are_listed_and_equal_the_api(eng):
    plan = q1(s("meta", meta={"source": "alerts", "rule": "rev-vs-plan"}, limit=3))
    r = ask(eng, "las 3 alertas de Revenue más grandes", plan)
    assert r.meta["outcome"] == "verified", r.answer_md
    api = sorted(_api_rule_alerts(eng._data, "rev-vs-plan"), key=lambda a: -abs(a.value))
    assert abs(api[0].value) > 1800  # the API's biggest is Pharma, NS
    md = r.answer_md
    for a in api[:3]:
        assert a.value_display in md, (a.value_display, md)
        assert a.severity in md and a.rule in md
    assert api[0].owner and f"· {api[0].owner}" in md  # owner shown with the alert
    for a in api[3:]:
        assert a.value_display not in md  # only the 3 asked for
    if "La mayor" in md:
        assert f"La mayor es de {api[0].value_display}" in md
    assert "La mayor es de −513,77" not in md


def test_a_largest_without_a_limit_is_by_size_too(eng):
    plan = q1(s("meta", meta={"source": "alerts", "rule": "rev-vs-plan"}))
    r = ask(eng, "alertas de Revenue, ¿de cuánto la mayor?", plan)
    api = sorted(_api_rule_alerts(eng._data, "rev-vs-plan"), key=lambda a: -abs(a.value))
    assert f"La mayor es de {api[0].value_display}" in r.answer_md
