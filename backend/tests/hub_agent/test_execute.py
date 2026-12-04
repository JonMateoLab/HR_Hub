"""The gate of ADR-0059 etapa 1: every figure the agent produces is the figure the screen shows.

Twenty-odd plans, written by hand, with no model anywhere. For each one the test writes out BY HAND the request the
corresponding screen makes and the field it reads, and then asserts that the executor's Fact carries exactly that
value. The two routes are independent on purpose: the agent reaches the figure through `queries.yaml`, the test
reaches it through a path typed here. If someone renames a response field, or rebinds a metric to the wrong
request, the contract still reads beautifully and this test goes red.

It is also the check that the deviation of the contract is real and not assumed: Chargeability's headline metrics
are bound to `/api/cargable/report`, and case `cg-state` compares them against `/api/cargable/summary`, the older
endpoint the design says they must agree with when nothing is filtered.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from app.hub_agent.answer import envelope, prose
from app.hub_agent.execute import Executor, dig
from app.hub_agent.plan import parse

# Values that exist in the synthetic fixtures; `test_the_picks_are_real` keeps this honest.
CG = {"country": "Spain", "l3": "A", "level": "Manager", "mgmt_level": "Managing Director"}
HC = {"l2": "SPP", "level": "Analyst"}
TA = {"l2": "SPP", "country": "Spain", "level": "7-Manager"}
AT = {"country": "Spain", "org2": "SPP", "level": "Manager"}


@dataclass(frozen=True)
class Case:
    """A plan, and the screen it has to agree with, written out by hand."""

    name: str
    plan: dict[str, Any]
    path: str  # what the SCREEN asks for
    params: dict[str, Any]
    fields: dict[str, str]  # metric id -> dotted field of the screen's response
    rows: str = ""  # dotted path to the screen's rows, for a breakdown
    under: str = ""  # a further path inside each row (HC Plan keeps the year under `cur`)


def _step(area: str, metrics: list[str], **kw: Any) -> dict[str, Any]:
    return {"id": "s1", "area": area, "metrics": metrics, **kw}


def cases() -> list[Case]:
    cg_head = {"chargeability": "chg", "goal": "goal", "fte": "fte", "var_goal_pp": "var_pp"}
    hc_fy = {"beg": "beg", "end": "end", "org_j": "org_j", "tot_a": "tot_a", "attr_rate": "attr_rate"}
    return [
        # ---- Chargeability: the headline, against the OLDER endpoint it must agree with
        Case(
            "cg-state",
            {"intent": "state", "steps": [_step("chargeability", list(cg_head), period="PTD")]},
            "/api/cargable/summary",
            {"period": "PTD"},
            {m: "total." + f for m, f in cg_head.items()},
        ),
        Case(
            "cg-state-qtd",
            {
                "intent": "state",
                "steps": [_step("chargeability", ["std_hrs", "chg_hrs", "deficit_hours"], period="QTD")],
            },
            "/api/cargable/summary",
            {"period": "QTD"},
            {"std_hrs": "total.std_hrs", "chg_hrs": "total.chg_hrs", "deficit_hours": "total.deficit_h"},
        ),
        Case(
            "cg-money",
            {
                "intent": "state",
                "steps": [_step("chargeability", ["mon_var_kusd", "prev_chg", "var_prev_pp"], period="PTD")],
            },
            "/api/cargable/summary",
            {"period": "PTD"},
            {
                "mon_var_kusd": "total.mon_var_kusd",
                "prev_chg": "total.prev_chg",
                "var_prev_pp": "total.var_prev_pp",
            },
        ),
        # ---- Chargeability filtered: the selection the screen is showing
        Case(
            "cg-country",
            {
                "intent": "state",
                "steps": [
                    _step(
                        "chargeability",
                        ["chargeability", "fte"],
                        period="PTD",
                        filters={"country": CG["country"]},
                    )
                ],
            },
            "/api/cargable/report",
            {"period": "PTD", "country": CG["country"]},
            {"chargeability": "head.chg", "fte": "head.fte"},
        ),
        Case(
            "cg-service",
            {
                "intent": "state",
                "steps": [
                    _step(
                        "chargeability",
                        ["chargeability", "goal", "var_goal_pp"],
                        period="PTD",
                        filters={"org_l3": CG["l3"]},
                    )
                ],
            },
            "/api/cargable/report",
            {"period": "PTD", "l3": CG["l3"]},
            {"chargeability": "head.chg", "goal": "head.goal", "var_goal_pp": "head.var_pp"},
        ),
        Case(
            "cg-level-filter",
            {
                "intent": "state",
                "steps": [
                    _step(
                        "chargeability",
                        ["chargeability", "fte"],
                        period="PTD",
                        filters={"level": CG["level"]},
                    )
                ],
            },
            "/api/cargable/report",
            {"period": "PTD", "level": CG["level"]},
            {"chargeability": "head.chg", "fte": "head.fte"},
        ),
        Case(
            "cg-two-filters",
            {
                "intent": "state",
                "steps": [
                    _step(
                        "chargeability",
                        ["chargeability"],
                        period="QTD",
                        filters={"country": CG["country"], "org_l3": CG["l3"]},
                    )
                ],
            },
            "/api/cargable/report",
            {"period": "QTD", "country": CG["country"], "l3": CG["l3"]},
            {"chargeability": "head.chg"},
        ),
        # ---- Chargeability broken down: one fact per row, against the screen's own table
        Case(
            "cg-by-service",
            {
                "intent": "compare",
                "steps": [_step("chargeability", ["chargeability", "fte"], period="PTD", breakdown="org_l3")],
            },
            "/api/cargable/views/service",
            {"period": "PTD"},
            {"chargeability": "chg", "fte": "fte"},
            rows="rows",
        ),
        Case(
            "cg-by-level",
            {
                "intent": "compare",
                "steps": [_step("chargeability", ["chargeability", "goal"], period="PTD", breakdown="level")],
            },
            "/api/cargable/views/level",
            {"period": "PTD"},
            {"chargeability": "chg", "goal": "goal"},
            rows="rows",
        ),
        Case(
            "cg-by-country",
            {
                "intent": "compare",
                "steps": [
                    _step("chargeability", ["chargeability", "fte"], period="PTD", breakdown="country")
                ],
            },
            "/api/cargable/views/dimension",
            {"dim": "country", "period": "PTD"},
            {"chargeability": "chg", "fte": "fte"},
            rows="rows",
        ),
        Case(
            "cg-by-mgmt-level",
            {
                "intent": "compare",
                "steps": [_step("chargeability", ["fte"], period="PTD", breakdown="mgmt_level")],
            },
            "/api/cargable/views/dimension",
            {"dim": "mgmt_level", "period": "PTD"},
            {"fte": "fte"},
            rows="rows",
        ),
        # ---- Chargeability hours: the Hours sheet, plain and filtered
        Case(
            "cg-hours",
            {
                "intent": "state",
                "steps": [_step("chargeability", ["bd_hrs", "category_share"], period="PTD")],
            },
            "/api/cargable/hours",
            {"cat": "BD", "period": "PTD"},
            {"bd_hrs": "hours", "category_share": "share"},
        ),
        Case(
            "cg-hours-country",
            {
                "intent": "state",
                "steps": [
                    _step("chargeability", ["susp_hrs"], period="PTD", filters={"country": CG["country"]})
                ],
            },
            "/api/cargable/hours",
            {"cat": "S&U", "period": "PTD", "country": CG["country"]},
            {"susp_hrs": "hours"},
        ),
        # ---- HC Plan
        Case(
            "hc-segments",
            {"intent": "state", "steps": [_step("hc-plan", list(hc_fy))]},
            "/api/hcplan/segments",
            {},
            dict(hc_fy),
            rows="rows",
            under="cur",
        ),
        Case(
            "hc-filtered",
            {
                "intent": "state",
                "steps": [_step("hc-plan", ["beg", "end", "tot_j"], filters={"l2": HC["l2"]})],
            },
            "/api/hcplan/segments",
            {"l2": HC["l2"]},
            {"beg": "beg", "end": "end", "tot_j": "tot_j"},
            rows="rows",
            under="cur",
        ),
        Case(
            "hc-by-level",
            {"intent": "compare", "steps": [_step("hc-plan", ["end", "vol_a"], breakdown="level")]},
            "/api/hcplan/dimension",
            {"by": "level"},
            {"end": "end", "vol_a": "vol_a"},
            rows="rows",
            under="cur",
        ),
        Case(
            "hc-by-country",
            {"intent": "compare", "steps": [_step("hc-plan", ["end", "pct_org"], breakdown="country")]},
            "/api/hcplan/dimension",
            {"by": "country"},
            {"end": "end", "pct_org": "pct_org"},
            rows="rows",
            under="cur",
        ),
        Case(
            "hc-evolution",
            {"intent": "trend", "steps": [_step("hc-plan", ["net"])]},
            "/api/hcplan/evolution",
            {},
            {"net": "net"},
            rows="points",
        ),
        # ---- Talent Acquisition
        Case(
            "ta-state",
            {
                "intent": "state",
                "steps": [_step("talent-acquisition", ["open", "filled", "canceled", "filled_pct"])],
            },
            "/api/talent/recruiting",
            {},
            {
                "open": "kpi.open",
                "filled": "kpi.filled",
                "canceled": "kpi.canceled",
                "filled_pct": "kpi.filled_pct",
            },
        ),
        Case(
            "ta-pipeline",
            {
                "intent": "state",
                "steps": [_step("talent-acquisition", ["cand_total", "cand_offers", "cand_joiners"])],
            },
            "/api/talent/recruiting",
            {},
            {
                "cand_total": "pipeline.kpi.total",
                "cand_offers": "pipeline.kpi.offers",
                "cand_joiners": "pipeline.kpi.joiners",
            },
        ),
        Case(
            "ta-filtered",
            {
                "intent": "state",
                "steps": [
                    _step("talent-acquisition", ["open", "open_overdue"], filters={"country": TA["country"]})
                ],
            },
            "/api/talent/recruiting",
            {"country": TA["country"]},
            {"open": "kpi.open", "open_overdue": "kpi.open_overdue"},
        ),
        Case(
            "ta-by-level",
            {
                "intent": "state",
                "steps": [_step("talent-acquisition", ["open", "filled"], filters={"level": TA["level"]})],
            },
            "/api/talent/recruiting",
            {"level": TA["level"]},
            {"open": "kpi.open", "filled": "kpi.filled"},
        ),
        # ---- Attrition
        Case(
            "at-state",
            {
                "intent": "state",
                "steps": [
                    _step("attrition", ["hc_end", "total_rate_12m", "voluntary_rate_12m", "avg_hc_12m"])
                ],
            },
            "/api/attrition/overview",
            {},
            {
                "hc_end": "kpi.hc_end",
                "total_rate_12m": "kpi.total_12m.rate",
                "voluntary_rate_12m": "kpi.voluntary_12m.rate",
                "avg_hc_12m": "kpi.avg_hc_12m",
            },
        ),
        Case(
            "at-country",
            {
                "intent": "state",
                "steps": [
                    _step("attrition", ["hc_end", "total_sep_12m"], filters={"country": AT["country"]})
                ],
            },
            "/api/attrition/overview",
            {"country": AT["country"]},
            {"hc_end": "kpi.hc_end", "total_sep_12m": "kpi.total_12m.n"},
        ),
        Case(
            "at-org2",
            {
                "intent": "state",
                "steps": [_step("attrition", ["hc_end", "year_growth"], filters={"org2": AT["org2"]})],
            },
            "/api/attrition/overview",
            {"org2": AT["org2"]},
            {"hc_end": "kpi.hc_end", "year_growth": "kpi.year_growth"},
        ),
        Case(
            "at-level",
            {
                "intent": "state",
                "steps": [_step("attrition", ["hc_end", "total_rate_12m"], filters={"level": AT["level"]})],
            },
            "/api/attrition/overview",
            {"level": AT["level"]},
            {"hc_end": "kpi.hc_end", "total_rate_12m": "kpi.total_12m.rate"},
        ),
    ]


CASES = {c.name: c for c in cases()}
assert len(CASES) == len(cases()), "two cases share a name"


def _screen(client, case: Case) -> dict[str, dict[str, Any]]:
    """What the screen shows, read the way the screen reads it: {row label: {metric: value}}."""
    res = client.get(case.path, params=case.params)
    assert res.status_code == 200, (
        f"{case.name}: the screen itself answered {res.status_code}: {res.text[:200]}"
    )
    body = res.json()
    if not case.rows:
        return {"": {m: dig(body, f) for m, f in case.fields.items()}}
    out = {}
    for row in dig(body, case.rows):
        sample = dig(row, case.under) if case.under else row
        out[str(row.get("label", ""))] = {m: dig(sample, f) for m, f in case.fields.items()}
    return out


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_figure_is_the_one_the_screen_shows(client, name):
    case = CASES[name]
    out = Executor(client).run(parse(case.plan))
    assert out.facts, f"{name}: the plan produced no fact at all; limits: {[n.text for n in out.notes]}"
    assert not [n for n in out.notes if n.kind == "refusal"], [n.text for n in out.notes]

    screen = _screen(client, case)
    seen = set()
    for fact in out.facts:
        assert fact.label in screen, f"{name}: the agent produced a row {fact.label!r} the screen has not"
        assert fact.metric in case.fields, f"{name}: unexpected metric {fact.metric}"
        assert fact.value == screen[fact.label][fact.metric], (
            f"{name}: {fact.metric} of {fact.label or 'the selection'} is {fact.value}, "
            f"the screen shows {screen[fact.label][fact.metric]}"
        )
        seen.add((fact.label, fact.metric))
    # and nothing was quietly dropped: every metric asked for came back for every row the agent read
    for label in {f.label for f in out.facts}:
        missing = set(case.fields) - {m for lab, m in seen if lab == label}
        assert not missing, f"{name}: {sorted(missing)} never came back for {label!r}"


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_fact_cites_a_cut_and_a_request(client, name):
    """ADR-0059 D-5: a figure with no cut and no request behind it is not publishable."""
    case = CASES[name]
    plan = parse(case.plan)
    out = Executor(client).run(plan)
    area = plan.steps[0].area
    assert out.cuts[area]["as_of"], f"{name}: {area} did not say which cut it answered"
    for fact in out.facts:
        assert fact.as_of == out.cuts[area]["as_of"]
        assert fact.path.startswith("/api/") and fact.query
        assert fact.display and fact.display != str(fact.value)  # a figure is shown in its declared unit


def test_the_picks_are_real(client):
    """The filter values this file types by hand are values the fixtures really have."""
    cg = client.get("/api/cargable/filter-options", params={"period": "PTD"}).json()
    assert CG["country"] in cg["countries"] and CG["l3"] in cg["l3"] and CG["level"] in cg["levels"]
    assert HC["l2"] in client.get("/api/hcplan/org-options").json()["l2"]
    ta = client.get("/api/talent/options").json()
    assert TA["country"] in ta["countries"] and TA["level"] in ta["levels"]
    at = client.get("/api/attrition/options").json()
    assert AT["country"] in at["countries"] and AT["org2"] in at["org2"] and AT["level"] in at["levels"]


def test_there_are_enough_plans_to_call_it_a_gate():
    """Etapa 1 asked for about twenty hand-written plans across the four areas."""
    assert len(CASES) >= 20
    areas = {c.plan["steps"][0]["area"] for c in CASES.values()}
    assert areas == {"chargeability", "hc-plan", "talent-acquisition", "attrition"}


def test_the_filters_asked_for_reach_the_request(client):
    """Design §3.4 check 2: what the user asked to narrow by is in the parameters that were actually sent."""
    for case in CASES.values():
        filters = case.plan["steps"][0].get("filters") or {}
        if not filters:
            continue
        out = Executor(client).run(parse(case.plan))
        sent = {k: v for call in out.calls if call.ok for k, v in call.params.items()}
        for value in filters.values():
            assert value in sent.values(), f"{case.name}: {value!r} never reached a request: {sent}"


def test_the_answer_carries_its_sources_and_its_cut(client):
    out = Executor(client).run(parse(CASES["cg-by-service"].plan))
    env = envelope(parse(CASES["cg-by-service"].plan), out)
    assert env["declared"]["sources"][0]["area"] == "chargeability"
    assert env["declared"]["sources"][0]["as_of"]
    assert "Sources and cut" in env["answer_md"]
    assert env["facts"] and all(f["source"]["path"].startswith("/api/") for f in env["facts"])
    assert prose(parse(CASES["cg-by-service"].plan), out)
