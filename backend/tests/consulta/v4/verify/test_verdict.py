"""Outcome, single retry, honest fallback and the false-rejection KPI (design 18 §8.3-§8.6)."""

from __future__ import annotations

import re

from app.agents.consulta.v4.qpl import MentionInfo, ValidationContext, plan_hash
from app.agents.consulta.v4.trace import TraceBuilder
from app.agents.consulta.v4.verify import (
    Alternative,
    FalseRejectionCounter,
    record_verdict,
    refused_verdict,
    unavailable_verdict,
    verify,
    with_annotations,
)
from app.agents.consulta.v4.verify.verdict import REASONS
from tests.consulta.v4.verify._fakes import FOOTER, Env, Excl, StepRes, query, rev_fact, step

CLIENT = "Master Client Level 1 Name"
FIG = re.compile(r"\d[\d.,]*\s*(?:k\$|k€|pp|%|x)(?![\w])")


def plan_fault_env():
    """A client mention the plan dropped: a VC-03 plan fault."""
    ctx = ValidationContext(
        level="bound", mentions={"m1": MentionInfo("m1", "client", "AIRBUS", family=CLIENT)}
    )
    return Env(ctx=ctx)


def exec_fault_env():
    """A number with no fact: VC-01, an engine/template bug."""
    return Env(answer_md=f"Revenue cerró **75.000,00 k$**.\n\n{FOOTER}")


def test_outcomes_when_everything_passes():
    assert verify(Env().input()).outcome == "verified"
    v = verify(Env(doc={"assumptions": ("Asumo Revenue",)}).input())
    assert v.outcome == "verified_with_assumption" and v.verified and v.show_figures
    sf = query(step(output="sin_fuente", measures=[], no_source={"reason": "topic", "topic": "pipeline"}))
    h = Env(
        plan=sf,
        facts=(),
        steps=(StepRes(output="sin_fuente", no_source_rule="HN-1"),),
        answer_md="Sin fuente para pipeline.",
    )
    v = verify(h.input())
    assert (v.outcome, v.verified, v.show_figures) == ("honest_no", True, False)
    cl = query(step(output="aclarar", measures=[], clarify={"slot": "metric"}))
    v = verify(Env(plan=cl, facts=(), steps=(StepRes(output="aclarar"),), answer_md="¿Qué medida?").input())
    assert (v.outcome, v.verified, v.show_figures) == ("clarify", False, False)


def test_non_checked_outcomes_never_show_figures():
    r, u = refused_verdict(), unavailable_verdict()
    assert (r.outcome, r.verified, r.show_figures) == ("refused", True, False)
    assert (u.outcome, u.verified, u.show_figures) == ("unavailable", False, False)


def test_a_plan_fault_gets_exactly_one_retry_and_forbids_the_rejected_plan():
    e = plan_fault_env()
    v = verify(e.input(), attempt=0, from_cache=True)
    assert v.retry is not None and not v.bug and not v.show_figures
    assert v.retry.forbid_plan_hash == plan_hash(e.plan) and v.retry.drop_cache is True
    assert any(c.startswith("VC-03:") for c in v.retry.codes)
    assert verify(e.input(), attempt=0).retry.drop_cache is False


def test_after_the_retry_a_hard_failure_is_failed_with_the_fallback_and_no_second_retry():
    v = verify(plan_fault_env().input(), attempt=1)
    assert v.outcome == "failed" and v.retry is None and v.fallback is not None and not v.show_figures


def test_an_execution_or_template_fault_is_a_bug_without_retry():
    v = verify(exec_fault_env().input(), attempt=0)
    assert v.outcome == "failed" and v.bug and v.retry is None and v.fallback is not None
    e = exec_fault_env()
    e.ctx = plan_fault_env().ctx  # plan fault AND exec fault together: the bug wins, no retry
    assert verify(e.input(), attempt=0).retry is None


def test_unproven_sin_fuente_is_a_plan_fault_but_a_text_denial_is_a_bug():
    sf = query(
        step(output="sin_fuente", measures=[], time={"period": "loaded"}, no_source={"reason": "period"})
    )
    e = Env(
        plan=sf,
        facts=(),
        steps=(StepRes(output="sin_fuente", no_source_rule="HN-2"),),
        answer_md="Sin dato para ese periodo.",
    )
    assert verify(e.input(), attempt=0).retry is not None
    den = Env(answer_md=f"El paquete no trae el recuento. Revenue **68.491,32 k$**.\n\n{FOOTER}")
    v = verify(den.input(), attempt=0)
    assert v.bug and v.retry is None


def test_fallback_has_the_designed_shape_and_never_a_figure():
    """Even when the doc, the understood line and the reason could hold the rejected figures."""
    e = exec_fault_env()
    e.doc = {"understood": "Revenue de 68.491,32 k$ del cierre"}  # a figure leaked into the description
    v = verify(e.input(), attempt=1, describe=lambda q: "Revenue del cierre")
    t = v.fallback.text
    assert t.startswith("He entendido: ") and "No puedo confirmar que esto responda a tu pregunta: " in t
    assert "¿Querías decir…?" in t and t.rstrip().endswith("[Reformular]")
    assert "68.491,32" not in t and "75.000,00" not in t and not FIG.search(t)
    assert not v.fallback.options  # nothing to offer: still no figures, and it says so with [Reformular] only


def test_fallback_does_not_say_he_entendido_twice():
    e = exec_fault_env()
    e.doc = {"understood": "He entendido: Revenue del cierre."}  # the pipeline's line already carries the prefix
    t = verify(e.input(), attempt=1, describe=lambda q: "Revenue del cierre").fallback.text
    assert t.startswith("He entendido: Revenue del cierre.") and t.count("He entendido") == 1


def test_fallback_options_come_from_distinct_alternatives_up_to_three_and_exclude_the_rejected_plan():
    e = plan_fault_env()
    alts = [
        Alternative(query(step(measures=[{"key": "Sales"}])), "first_attempt"),
        Alternative(query(step(measures=[{"key": "Sales"}])), "retry"),  # same plan: dedup
        Alternative(query(step(measures=[{"key": "Revenue"}, {"key": "Sales"}])), "retry"),
        Alternative(query(step(measures=[{"key": "CCI%"}])), "ambiguity", label="Leyendo CCI%"),
        Alternative(query(step(measures=[{"key": "B2B"}])), "ambiguity"),
        Alternative(
            query(step(measures=[{"key": "Missing Revenues"}])), "retry", ok=False
        ),  # failed exec checks
        Alternative(e.plan, "retry"),  # the rejected plan itself
    ]
    v = verify(e.input(), attempt=1, describe=lambda q: f"Plan {len(q.steps[0].measures)}", alternatives=alts)
    opts = v.fallback.options
    assert len(opts) == 3 and len({plan_hash(o.query) for o in opts}) == 3
    assert plan_hash(e.plan) not in {plan_hash(o.query) for o in opts}
    assert all(f"[{o.label}]" in v.fallback.text for o in opts)


def test_fallback_offers_the_variant_without_the_unbindable_condition():
    cond = {"op": "cmp", "measure": {"key": "Revenue"}, "cmp": ">", "threshold": {"value": 0, "unit": "k$"}}
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": CLIENT}], condition=cond))
    e = Env(plan=plan, answer_md=f"Revenue cerró **75.000,00 k$**.\n\n{FOOTER}")
    from app.agents.consulta.v4.verify.checks import Finding
    from app.agents.consulta.v4.verify.verdict import variant_without_slot

    alt = variant_without_slot(e.plan, [Finding("VC-03", "fail", "x", "m", path="steps[0].condition")])
    assert alt.source == "variant" and alt.query.steps[0].condition is None


def test_every_hard_check_that_blocks_has_a_figure_free_reason():
    assert not any(FIG.search(r) or re.search(r"\d", r) for r in REASONS.values())
    assert set(REASONS) == {f"VC-{i:02d}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 15, 16, 17)}


def test_annotations_never_change_the_outcome_and_are_added_to_the_caveats():
    sr = StepRes(facts=(rev_fact(),), excluded=(Excl("base", 4),))
    e = Env(steps=(sr,))
    v = verify(e.input())
    assert v.outcome == "verified" and v.checks["VC-12"] == "annotated"
    doc = with_annotations(e.input().doc, v)
    assert any("4" in c for c in doc.caveats)
    assert with_annotations(doc, verify(Env().input())) is doc


def test_verdict_goes_to_the_trace_with_the_vc_statuses():
    tb = TraceBuilder("v3")
    v = verify(plan_fault_env().input(), attempt=1)
    record_verdict(tb, v, retried=True)
    vt = tb.build().verdict
    assert vt.outcome == "failed" and vt.checks["VC-03"] == "fail" and vt.checks["VC-01"] == "pass"
    assert vt.retry is True and vt.bug is False
    record_verdict(tb, verify(exec_fault_env().input()))
    assert tb.trace.verdict.bug is True


def test_false_rejection_counter():
    c = FalseRejectionCounter()
    for o in ["verified"] * 17 + ["verified_with_assumption", "failed", "clarify"]:
        c.add(o)
    c.add("refused", expected="refuse")  # not an "answer" turn: out of the denominator
    c.add("unavailable")
    assert (c.answer_turns, c.failed, c.unverified, c.unavailable) == (21, 1, 1, 1)
    assert abs(c.false_rejection - 2 / 21) < 1e-9 and not c.within_target()
    ok = FalseRejectionCounter()
    for _ in range(19):
        ok.add("verified")
    ok.add("failed")
    assert ok.false_rejection == 0.05 and ok.within_target()
    assert FalseRejectionCounter().false_rejection is None


def test_false_rejection_from_traces_with_expected_labels():
    traces = []
    for oc in ["verified", "failed", "refused"]:
        tb = TraceBuilder("v3")
        tb.trace.verdict.outcome = oc
        traces.append(tb.build())
    c = FalseRejectionCounter.from_traces(traces, {traces[2].trace_id: "refuse"})
    assert c.answer_turns == 2 and c.failed == 1 and c.false_rejection == 0.5
    assert c.production_proxy == 1 / 3
