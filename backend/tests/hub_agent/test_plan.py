"""What the agent must NOT answer, and what it says instead (ADR-0059 D-1/D-3, design §2.4).

Half of this job is refusing. A cross-area agent that is willing to put any two numbers in the same sentence is
worse than no agent, because the sentence looks authoritative. So every refusal the crosswalk wrote down is
exercised here with a plan that would trigger it, and the words the user gets are checked to be the contract's
own words rather than something this code improvised.

There is no model and no engine in this file: a plan is refused before anything is called.
"""

from __future__ import annotations

import pytest

from app.hub_agent.answer import WroteANumber, fill, refusal
from app.hub_agent.execute import Outcome
from app.hub_agent.facts import Fact
from app.hub_agent.plan import PlanError, Refused, forbidden, parse, validate


def _plan(*steps, **kw):
    return parse({"intent": kw.pop("intent", "state"), "steps": list(steps), **kw})


def _s(sid, area, metrics, **kw):
    return {"id": sid, "area": area, "metrics": metrics, **kw}


# ---------------------------------------------------------------- the schema itself
@pytest.mark.parametrize(
    "raw",
    [
        {"intent": "guess", "steps": [_s("s1", "chargeability", ["fte"])]},  # not an intent
        {"intent": "state", "steps": []},  # a plan that reads nothing
        {"intent": "state", "steps": [_s("s9", "chargeability", ["fte"])]},  # step ids are s1..s4
        {"intent": "state", "steps": [_s("s1", "chargeability", [])]},  # a step with no metric
        {
            "intent": "state",
            "steps": [{"id": "s1", "area": "chargeability", "metrics": ["fte"], "value": 12}],
        },  # a FIGURE
        {
            "intent": "state",
            "steps": [_s("s1", "chargeability", ["fte"])],
            "sql": "select 1",
        },  # anything extra
    ],
)
def test_a_plan_that_does_not_fit_the_schema_never_runs(raw):
    with pytest.raises(PlanError):
        parse(raw)


def test_a_plan_carries_no_figure_at_all():
    """The schema is the guarantee, not a convention: there is nowhere in a Plan to put a number."""
    plan = _plan(_s("s1", "chargeability", ["chargeability"], period="PTD"))
    assert "value" not in type(plan.steps[0]).model_fields
    assert not any(isinstance(v, int | float) for v in plan.steps[0].model_dump().values())


# ---------------------------------------------------------------- what the catalogue refuses
def test_an_invented_metric_is_an_error_not_an_answer():
    with pytest.raises(PlanError, match="no metric"):
        validate(_plan(_s("s1", "attrition", ["rotacion_magica"])))


def test_an_internal_metric_says_why_it_cannot_be_asked_for():
    with pytest.raises(PlanError, match="not served"):
        validate(_plan(_s("s1", "chargeability", ["official_target"])))


def test_a_period_the_request_does_not_take_is_an_error():
    with pytest.raises(PlanError, match="period"):
        validate(_plan(_s("s1", "chargeability", ["chargeability"], period="FY27")))


def test_a_ref_to_a_step_that_does_not_exist_yet_is_an_error():
    with pytest.raises(PlanError, match="ref"):
        validate(_plan(_s("s1", "chargeability", ["fte"], ref="s2")))


# ---------------------------------------------------------------- what the crosswalk refuses, in its own words
def test_supply_and_demand_is_answered_not_errored():
    """It is a real question with a real answer («that area is not built yet»), not a malformed plan."""
    with pytest.raises(Refused) as e:
        validate(_plan(_s("s1", "supply-demand", ["whatever"])))
    assert "construcción" in e.value.words


def test_the_two_attrition_rates_are_never_put_side_by_side():
    with pytest.raises(Refused) as e:
        validate(
            _plan(
                _s("s1", "hc-plan", ["attr_rate"]),
                _s("s2", "attrition", ["total_rate_12m"]),
                intent="compare",
            )
        )
    assert "denominador" in e.value.reason.lower() or "denominador" in e.value.words.lower()
    assert len(e.value.words) > 40


def test_two_areas_without_a_declared_cross_do_not_share_an_answer():
    with pytest.raises(PlanError, match="no cross"):
        validate(
            _plan(
                _s("s1", "chargeability", ["fte"], period="PTD"),
                _s("s2", "talent-acquisition", ["cand_total"]),
                intent="state",
            )
        )


def test_an_undeclared_join_is_refused_with_the_ones_that_do_hold():
    with pytest.raises(Refused) as e:
        validate(
            _plan(
                _s("s1", "chargeability", ["fte"], period="PTD"),
                _s("s2", "attrition", ["hc_end"]),
                intent="compare",
                cross={"on": "by-org-unit", "areas": ["chargeability", "attrition"]},
            )
        )
    assert "by-country" in e.value.words  # it says what you CAN ask for


def test_talent_is_kept_out_of_the_level_join_and_told_why():
    """`by-level-group` holds for three areas. Talent is named as excluded, and asking anyway says which it is."""
    with pytest.raises(Refused) as e:
        validate(
            _plan(
                _s("s1", "attrition", ["hc_end"]),
                _s("s2", "talent-acquisition", ["cand_total"]),
                intent="compare",
                cross={"on": "by-level-group", "areas": ["attrition", "talent-acquisition"]},
            )
        )
    assert "Management Level" in e.value.words


def test_the_refusal_is_about_the_question_not_about_the_pair_of_areas():
    """The rule the etapa 1 gate forced into the open.

    `by-country` declares all four areas joinable narratively. If any pair that appears in `forbidden` were banned
    outright, five of that join's six pairs would be unusable -- and the crosswalk's own answers say the opposite
    («I can give you the two figures separately»). So `forbidden` now names the METRICS of the calculation that
    does not hold, and only those are refused.
    """
    cross = {"on": "by-country", "areas": ["hc-plan", "attrition"]}
    rates = _plan(
        _s("s1", "hc-plan", ["attr_rate"]),
        _s("s2", "attrition", ["total_rate_12m"]),
        intent="compare",
        cross=cross,
    )
    with pytest.raises(Refused, match="two-attritions"):
        validate(rates)
    assert [f["id"] for f in forbidden(rates)] == ["two-attritions"]

    headcount = _plan(
        _s("s1", "hc-plan", ["end"]),
        _s("s2", "attrition", ["hc_end"]),
        intent="compare",
        cross=cross,
    )
    assert forbidden(headcount) == []
    assert set(validate(headcount)) == {"hc-plan", "attrition"}


def test_a_breakdown_no_request_serves_is_refused_by_name():
    with pytest.raises(Refused) as e:
        validate(_plan(_s("s1", "attrition", ["hc_end"], breakdown="country")))
    assert "country" in e.value.words and "do not group" in e.value.words


def test_a_country_cross_that_is_declared_passes():
    """The counterpart: the one join that does hold is not refused."""
    cats = validate(
        _plan(
            _s("s1", "chargeability", ["fte"], period="PTD"),
            _s("s2", "hc-plan", ["end"]),
            intent="compare",
            cross={"on": "by-country", "areas": ["chargeability", "hc-plan"]},
        )
    )
    assert set(cats) == {"chargeability", "hc-plan"}


# ---------------------------------------------------------------- the writer may not type a digit
def _out() -> Outcome:
    out = Outcome()
    out.facts.append(
        Fact(
            "f1",
            "s1",
            "chargeability",
            "chargeability",
            "",
            0.857,
            "pct",
            "85,7 %",
            "report",
            "/api/cargable/report",
        )
    )
    return out


def test_the_code_puts_the_figures_in_and_the_writer_only_leaves_holes():
    assert fill("Chargeability is {f1} this fortnight.", _out()) == "Chargeability is 85,7 % this fortnight."


def test_prose_with_a_digit_in_it_is_not_published():
    with pytest.raises(WroteANumber):
        fill("Chargeability is 85.7% this fortnight.", _out())


def test_a_hole_that_is_not_a_fact_is_not_published():
    with pytest.raises(WroteANumber, match="f9"):
        fill("Chargeability is {f9}.", _out())


def test_a_refusal_answer_carries_no_figure_and_says_why():
    env = refusal("Those two rates do not share a denominator.", "two-attritions")
    assert env["facts"] == [] and env["verified"] is False and env["outcome"] == "refused"
    assert env["declared"]["limits"][0]["text"] == "two-attritions"
