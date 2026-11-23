"""One accept and one reject per QV rule (design §3.3). Each case names the rule it exercises; the rejecting case
must fail with exactly that code, the accepting one must pass the whole pipeline."""

from __future__ import annotations

import copy
import dataclasses
import sys

import pytest

from app.agents.consulta.v4.qpl import (
    MentionInfo,
    NumberInfo,
    Query,
    ResultInfo,
    ValidationContext,
    load_catalog,
    parse_turn_plan,
    perimeter_terms,
    validate,
)
from app.agents.consulta.v4.qpl.validate import RULES

CAT = load_catalog()
CLIENT = "Master Client Level 1 Name"
REV = {"key": "Revenue"}


def step(**kw):
    return {"id": "s1", "output": "valor", "measures": [REV], **kw}


def q(*steps, **kw):
    return {"type": "query", "steps": list(steps) or [step()], **kw}


def mctx(*ms, nums=(), **kw):
    return ValidationContext(mentions={m.id: m for m in ms}, numbers={n.id: n for n in nums}, **kw)


def codes(plan, ctx=None, cat=CAT):
    return [e.code for e in validate(plan, cat, ctx)]


def ok(plan, ctx=None, cat=CAT):
    assert validate(plan, cat, ctx) == []


def bad(code, plan, ctx=None, cat=CAT):
    got = validate(plan, cat, ctx)
    assert got and got[0].code == code, got
    assert got[0].message_es


def with_step(**kw):
    return q(step(**kw))


def test_every_rule_has_its_own_code():
    assert set(RULES) == {f"QV-{i:02d}" for i in range(2, 30)}


# ---- QV-01
def test_qv01():
    ok(q())
    bad("QV-01", {"type": "query", "steps": [step()], "extra": 1})
    bad("QV-01", {"type": "query", "steps": []})
    bad("QV-01", {"type": "nope"})
    bad("QV-01", "{not json")
    bad("QV-01", q(step(limit=99)))


# ---- QV-02
def test_qv02():
    ok(with_step(measures=[{"key": "Backlog Months"}]))
    bad("QV-02", with_step(measures=[{"key": "Invented KPI"}]))
    bad("QV-02", with_step(group_by=[{"kind": "dim", "name": "Nope"}]))
    bad("QV-02", with_step(group_by=[{"kind": "measure_axis", "name": "nope"}]))
    bad("QV-02", with_step(perimeter={"op": "set", "name": "nope"}))
    bad("QV-02", with_step(perimeter={"op": "set", "name": "responsable_block", "member": "ZZ"}))
    bad("QV-02", with_step(output="meta", meta={"source": "alerts", "rule": "no-such-rule"}))
    bad("QV-02", with_step(output="sin_fuente", no_source={"reason": "topic", "topic": "no-such"}))
    ok(with_step(output="meta", meta={"source": "alerts", "rule": "rev-vs-plan"}))
    # ADR-0003: the operations variant is only for the B/(W) Plan family
    ok(
        with_step(
            measures=[{"key": "Revenue", "variant": "operations", "vs": {"base": "plan", "form": "abs"}}]
        )
    )
    bad("QV-02", with_step(measures=[{"key": "B2B", "variant": "operations"}]))


# ---- QV-03
def test_qv03():
    cond = lambda t: {"op": "cmp", "measure": REV, "cmp": ">", "threshold": t}  # noqa: E731
    ok(with_step(condition=cond({"number": "n1"})), mctx(nums=[NumberInfo("n1", 5, "M$")]))
    ok(with_step(condition=cond({"value": 0})))
    bad("QV-03", with_step(condition=cond({"value": 1000})))
    bad("QV-03", with_step(condition=cond({"value": 1000, "unit": "k$"})))
    bad("QV-03", with_step(condition=cond({})))
    bad("QV-03", with_step(condition=cond({"number": "n1", "value": 0})))
    bad("QV-03", with_step(perimeter={"op": "filter", "dim": "Sub-CG", "values": ["LS"]}))
    # bound level: filters and engine values are what the code writes, mentions must be gone
    b = ValidationContext(level="bound")
    ok(
        with_step(
            perimeter={"op": "filter", "dim": "Sub-CG", "values": ["LS"]},
            condition=cond({"value": 1000, "unit": "k$"}),
        ),
        b,
    )
    bad("QV-03", with_step(condition=cond({"number": "n1"})), b)
    bad("QV-03", with_step(perimeter={"op": "mention", "id": "m1"}), b)


# ---- QV-04
def test_qv04():
    client = MentionInfo("m1", "client", "AIRBUS", family=CLIENT)
    ok(with_step(perimeter={"op": "mention", "id": "m1"}), mctx(client))
    bad("QV-04", with_step(perimeter={"op": "mention", "id": "m9"}), mctx(client))
    bad(
        "QV-04",
        with_step(perimeter={"op": "mention", "id": "m1"}),
        mctx(MentionInfo("m1", "metric", "Revenue")),
    )
    cond = {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"number": "n1"}}
    bad("QV-04", with_step(condition=cond), mctx(nums=[]))
    bad("QV-04", with_step(condition=cond), mctx(nums=[NumberInfo("n1", 3, None, "count")]))
    # the limit is the one figure the LLM copies: it must be a count read from the question
    n3 = [NumberInfo("n1", 3, None, "count")]
    gb = [{"kind": "dim", "name": CLIENT}]
    ok(with_step(output="ranking", group_by=gb, limit=3), mctx(nums=n3))
    bad("QV-04", with_step(output="ranking", group_by=gb, limit=7), mctx(nums=n3))
    ok(with_step(output="ranking", group_by=gb, limit=5), mctx(nums=[]))  # the policy default
    # definition term must be glossary / metric / dimension
    d = with_step(output="definicion", measures=[], definition={"term": "m1"})
    ok(d, mctx(MentionInfo("m1", "glossary", "pequeñas cuentas")))
    bad("QV-04", d, mctx(MentionInfo("m1", "client", "AIRBUS")))


# ---- QV-05
def test_qv05_unconsumed_mention_is_an_error():
    plan = with_step(perimeter={"op": "mention", "id": "m1"})
    c1 = MentionInfo("m1", "client", "AIRBUS", family=CLIENT)
    c2 = MentionInfo("m2", "client", "AMADEUS", family=CLIENT)
    ok(plan, mctx(c1))
    bad("QV-05", plan, mctx(c1, c2))  # the v2 "filter silently dropped"
    ok(plan, mctx(c1, MentionInfo("m2", "courtesy", ignorable=True)))
    ok(plan, mctx(c1, c2, ignored=frozenset({"m2"})))
    bad("QV-05", plan, mctx(c1, MentionInfo("m3", "metric", "Sales")))  # metric asked, Revenue answered
    bad("QV-05", plan, mctx(c1, nums=[NumberInfo("n1", 2, "M$")]))  # a threshold read and never used
    bad("QV-05", plan, mctx(c1, MentionInfo("m4", "vs_lfy", "lfy")))
    ok(
        with_step(output="sin_fuente", no_source={"reason": "topic", "topic": "pipeline"}),
        mctx(MentionInfo("m1", "client", "X")),
    )


def test_qv05_a_vs_plan_measure_consumes_the_b_w_plan_metric_mention():
    """qset2 S033/S041/S043/S058: bind spells «Sales B/(W) Plan» as key + vs; the executed plan (VC-03) still consumes it."""
    c1 = MentionInfo("m1", "client", "AIRBUS", family=CLIENT)
    plan = with_step(
        perimeter={"op": "mention", "id": "m1"},
        measures=[{"key": "Revenue"}, {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
    )
    ok(plan, mctx(c1, MentionInfo("m2", "metric", "Revenue B/(W) Plan")))
    bad("QV-05", plan, mctx(c1, MentionInfo("m2", "metric", "Sales B/(W) Plan")))  # another measure stays unconsumed


# ---- QV-06
def test_qv06():
    plan = with_step(perimeter={"op": "set", "name": "small_accounts"})
    ok(plan, ValidationContext(provenance=frozenset({"set:small_accounts"})))
    bad("QV-06", plan, ValidationContext(provenance=frozenset()))
    blk = with_step(perimeter={"op": "set", "name": "responsable_block", "member": "NS"})
    ok(blk, ValidationContext(provenance=frozenset({"set:responsable_block"})))
    bad("QV-06", blk, ValidationContext(provenance=frozenset({"set:responsable_block:AG"})))
    f = with_step(perimeter={"op": "filter", "dim": "Sub-CG", "values": ["LS"]})
    b = ValidationContext(level="bound", provenance=frozenset({"filter:Sub-CG=LS"}))
    ok(f, b)
    bad("QV-06", f, dataclasses.replace(b, provenance=frozenset({"filter:Sub-CG=RTL"})))


# ---- QV-07
def test_qv07_no_k_dollar_with_k_euro():
    cond = lambda m, n: {"op": "cmp", "measure": m, "cmp": ">", "threshold": {"number": n}}  # noqa: E731
    lfy = {"key": "Revenue", "vs": {"base": "lfy", "form": "abs"}}  # k€
    ok(with_step(condition=cond(lfy, "n1")), mctx(nums=[NumberInfo("n1", 1, "M€")]))
    bad("QV-07", with_step(condition=cond(lfy, "n1")), mctx(nums=[NumberInfo("n1", 1, "M$")]))
    bad("QV-07", with_step(condition=cond(REV, "n1")), mctx(nums=[NumberInfo("n1", 1, "M€")]))
    b = ValidationContext(level="bound")
    t = lambda u: {"op": "cmp", "measure": lfy, "cmp": ">", "threshold": {"value": 5, "unit": u}}  # noqa: E731
    ok(with_step(condition=t("k€")), b)
    bad("QV-07", with_step(condition=t("k$")), b)
    # steps that compose measures cannot mix currencies either; `comparar` shows them separately
    mixed = [REV, {"key": "Revenue Restated"}]
    bad(
        "QV-07", with_step(output="composicion", measures=mixed, group_by=[{"kind": "dim", "name": "Sub-CG"}])
    )
    ok(
        with_step(
            output="comparar",
            measures=mixed,
            sides={"perimeters": [{"op": "all"}, {"op": "set", "name": "top_client"}]},
        )
    )


# ---- QV-08
def test_qv08():
    vs = lambda b, f: [{"key": "Revenue", "vs": {"base": b, "form": f}}]  # noqa: E731
    ok(with_step(measures=vs("plan", "attainment")))
    ok(with_step(measures=[{"key": "CCI%", "vs": {"base": "lfy", "form": "bps"}}]))
    bad("QV-08", with_step(measures=vs("plan", "pp")))  # an amount has no pp
    bad("QV-08", with_step(measures=[{"key": "CCI%", "vs": {"base": "plan", "form": "pct"}}]))
    bad("QV-08", with_step(measures=[{"key": "Total Backlog", "vs": {"base": "plan", "form": "abs"}}]))
    bad("QV-08", with_step(measures=[{"key": "Revenue", "vs": {"base": "lfy", "form": "attainment"}}]))
    got = validate(with_step(measures=[{"key": "Total Backlog", "vs": {"base": "plan", "form": "abs"}}]), CAT)
    assert "contratos firmados" in got[0].hint  # the catalog's own reason travels with the error


# ---- QV-09
@pytest.mark.parametrize(
    "key,num,good",
    [
        ("Revenue", NumberInfo("n1", 1, "M$"), True),
        ("Revenue", NumberInfo("n1", 1, None), True),  # money without unit: the measure's unit (§4.2, ISSUE-041)
        ("Revenue", NumberInfo("n1", 5, "%"), False),
        ("CCI%", NumberInfo("n1", 50, "%"), True),
        ("CCI%", NumberInfo("n1", 2, "pp"), True),
        ("CCI%", NumberInfo("n1", 0.5, None), False),
        ("B2B", NumberInfo("n1", 0.5, None), True),
        ("B2B", NumberInfo("n1", 50, "%"), True),  # B2B is a ratio shown in x: 50 % = 0,5x (hold-out stream 2, ISSUE-102)
        ("B2B", NumberInfo("n1", 1.2, "x"), True),
        ("B2B", NumberInfo("n1", 500, "k$"), False),  # a money threshold is never applied to a ratio
        ("CCI%", NumberInfo("n1", 1.2, "x"), False),
        ("Backlog Months", NumberInfo("n1", 6, "months"), True),
        ("Backlog Months", NumberInfo("n1", 1, "M$"), False),
    ],
)
def test_qv09(key, num, good):
    plan = with_step(
        condition={"op": "cmp", "measure": {"key": key}, "cmp": ">", "threshold": {"number": "n1"}}
    )
    ctx = mctx(nums=[num])
    if good:
        ok(plan, ctx)
    else:
        bad("QV-09", plan, ctx)


def test_qv09_conversions():
    from app.agents.consulta.v4.qpl import to_engine

    assert to_engine(1, "M$", "k$") == 1000
    assert to_engine(50, "%", "ratio", "pct_ratio") == 0.5
    assert to_engine(0.5, None, "ratio", "multiple") == 0.5
    assert to_engine(2, "pp", "pp") == pytest.approx(0.02)
    assert to_engine(6, "months", "months") == 6
    assert to_engine(1, "years", "months") == 12


# ---- QV-10 / QV-11
def test_qv10():
    cl, sub = {"kind": "dim", "name": CLIENT}, {"kind": "dim", "name": "Sub-CG"}
    ok(with_step(group_by=[cl, sub]))
    bad("QV-10", with_step(group_by=[cl, cl]))
    bad("QV-10", with_step(group_by=[{"kind": "dim", "name": "B"}]))  # row type is not a business axis
    mm = [{"kind": "dim", "name": "MM-Cluster"}]
    bad("QV-10", with_step(group_by=mm))
    ok(with_step(group_by=mm, perimeter={"op": "set", "name": "mid_market"}))
    ok(with_step(group_by=mm), ValidationContext(mm_context=True))
    bad(
        "QV-10",
        {
            "type": "patch",
            "ops": [{"op": "set_group_by", "group_by": [cl, sub, {"kind": "dim", "name": "Cluster"}]}],
        },
    )


def test_qv11_cross_hierarchy_needs_its_note():
    gb = [{"kind": "dim", "name": "Cluster"}, {"kind": "dim", "name": "Sub-Ind"}]
    ok(with_step(group_by=gb))
    d = CAT.dims["Cluster"]
    cat2 = dataclasses.replace(CAT, dims={**CAT.dims, "Cluster": dataclasses.replace(d, note=None)})
    bad("QV-11", with_step(group_by=gb), cat=cat2)


# ---- QV-12 .. QV-17
def test_qv12():
    ok(with_step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    ok(with_step(output="ranking", order={"by": REV, "dir": "desc"}))
    bad("QV-12", with_step(output="ranking"))


def test_qv13(monkeypatch):
    monkeypatch.setattr(sys.modules["app.agents.consulta.v4.qpl.validate"], "ROWS_POPULATION_BUILT", True)
    cl = {"kind": "dim", "name": CLIENT}
    ok(with_step(output="conteo", measures=[], population=cl))
    bad("QV-13", with_step(output="conteo", measures=[]))
    bad("QV-13", with_step(output="conteo", measures=[], population={"kind": "dim", "name": "Segment"}))
    ok(with_step(output="conteo", population="rows"))
    bad("QV-13", with_step(output="conteo", measures=[], population="rows"))
    bad("QV-13", with_step(output="valor", population="rows"))
    mm = {"kind": "dim", "name": "MM-Cluster"}
    bad("QV-13", with_step(output="conteo", measures=[], population=mm))
    ok(with_step(output="conteo", measures=[], population=mm, perimeter={"op": "set", "name": "mid_market"}))


def test_qv13_rows_are_accepted_now_that_the_stages_past_validation_count_them(monkeypatch):
    """S075 / S105: `rows` once passed validation while the executor counted groups («1 de 1 grupos»). WP-F built the
    count of rows; the flag is the switch that puts the rule back on a build without it."""
    ok(with_step(output="conteo", measures=[{"key": "Missing Revenues"}], population="rows"))
    monkeypatch.setattr(sys.modules["app.agents.consulta.v4.qpl.validate"], "ROWS_POPULATION_BUILT", False)
    bad("QV-13", with_step(output="conteo", measures=[{"key": "Missing Revenues"}], population="rows"))


def test_qv13_rows_need_a_single_row_type(monkeypatch):
    monkeypatch.setattr(sys.modules["app.agents.consulta.v4.qpl.validate"], "ROWS_POPULATION_BUILT", True)
    ok(with_step(output="conteo", measures=[{"key": "Missing Revenues"}], population="rows"))
    cat2 = dataclasses.replace(CAT, row_types={**CAT.row_types, "Revenue": frozenset({"MMB", "EAC"})})
    bad("QV-13", with_step(output="conteo", measures=[REV], population="rows"), cat=cat2)


def test_qv14():
    two = {"perimeters": [{"op": "mention", "id": "m1"}, {"op": "mention", "id": "m2"}], "winner": "max"}
    es = MentionInfo("m1", "dim_value", "Spain", family="Country/ Location")
    pt = MentionInfo("m2", "dim_value", "Portugal", family="Country/ Location")
    ok(with_step(output="comparar", sides=two), mctx(es, pt))
    bad("QV-14", with_step(output="comparar", sides=two), mctx(es, dataclasses.replace(pt, family="Sub-CG")))
    bad("QV-14", with_step(output="comparar"))
    bad("QV-14", with_step(output="comparar", measures=[], sides=two), mctx(es, pt))
    bad("QV-14", with_step(sides=two), mctx(es, pt))


def test_qv15():
    rel = [{"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}]
    g = [{"kind": "dim", "name": "Sub-CG"}]
    ok(with_step(output="puente", measures=rel, group_by=g))
    bad("QV-15", with_step(output="puente", measures=[REV], group_by=g))
    pp = [{"key": "CCI%", "vs": {"base": "plan", "form": "pp"}}]
    bad("QV-15", with_step(output="puente", measures=pp, group_by=g))  # a bridge is for amounts
    ok(with_step(output="contribucion", measures=pp, group_by=g))
    ok(with_step(output="drivers", measures=rel))
    bad("QV-15", with_step(output="drivers", measures=[]))


def test_qv16():
    g = [{"kind": "dim", "name": "Sub-CG"}]
    ok(with_step(output="composicion", measures=[REV], group_by=g))
    bad("QV-16", with_step(output="composicion", measures=[{"key": "CCI%"}], group_by=g))
    ok(
        with_step(
            output="composicion",
            measures=[{"key": "CCI%"}],
            group_by=[{"kind": "measure_axis", "name": "backlog_horizonte"}],
        )
    )


def test_qv17():
    ok(with_step(time={"period": "q1"}))  # the loaded close is FY27 Sep, Q1
    ok(with_step(time={"period": "other"}, output="sin_fuente", no_source={"reason": "period"}))
    bad("QV-17", with_step(time={"period": "other", "asked": "Octubre"}))
    bad("QV-17", with_step(time={"period": "q1"}), ValidationContext(loaded_quarters=frozenset({"Q2"})))


# ---- QV-18 / QV-19
def test_qv18():
    ref = lambda **r: {"op": "ref", "ref": {"turn": -1, **r}}  # noqa: E731
    shown = (ResultInfo(-1, "s1", 3, ("AIRBUS", "SONAE", "ACS"), "L1"),)
    c = lambda *ms, **kw: mctx(*ms, results=shown, load_id="L1", **kw)  # noqa: E731
    ok(with_step(perimeter=ref(select="nth", n=2)), c())
    bad("QV-18", with_step(perimeter=ref(select="nth", n=4)), c())
    bad("QV-18", with_step(perimeter=ref(select="nth")), c())  # nth without n
    bad("QV-18", with_step(perimeter=ref(select="all")), dataclasses.replace(c(), results=()))
    bad(
        "QV-18",
        with_step(perimeter=ref(select="all")),
        dataclasses.replace(c(), results=(ResultInfo(-1, "s1", 0, (), "L1"),)),
    )
    sonae = MentionInfo("m1", "client", "SONAE", label="Sonae", family=CLIENT)
    ok(with_step(perimeter=ref(select="named", mention="m1")), c(sonae))
    bad(
        "QV-18",
        with_step(perimeter=ref(select="named", mention="m1")),
        c(dataclasses.replace(sonae, label="Inditex")),
    )
    bad("QV-18", with_step(perimeter=ref(select="all")), dataclasses.replace(c(), load_id="L2"))  # §6.6
    bad("QV-18", {"type": "patch", "ops": [{"op": "focus", "ref": {"turn": 0, "select": "all"}}]})


def test_qv19():
    inref = {"op": "in", "ref": {"turn": 0, "step": "s1"}}
    s1 = step(output="meta", meta={"source": "alerts"})
    s2 = {
        "id": "s2",
        "output": "ranking",
        "measures": [REV],
        "group_by": [{"kind": "dim", "name": CLIENT}],
        "condition": inref,
    }
    ok(q(s1, s2, show=["s2"]))
    bad("QV-19", q(step(condition=inref), show=["s1"]))  # a step cannot reference itself
    s1_fwd = {**s1, "condition": {"op": "in", "ref": {"turn": 0, "step": "s2"}}}
    bad("QV-19", q(s1_fwd, s2, show=["s2"]))
    bad("QV-19", q(s1, {**s2, "id": "s1"}))
    bad("QV-19", q({**s1, "perimeter": {"op": "ref", "ref": {"turn": 0, "step": "last"}}}, s2))


# ---- QV-20 / QV-21 / QV-22 / QV-23 / QV-24
def test_qv20():
    ok(with_step(output="meta", measures=[], meta={"source": "load"}))
    bad("QV-20", with_step(output="meta", measures=[]))
    bad("QV-20", with_step(meta={"source": "load"}))
    prov = {"source": "provenance"}
    bad("QV-20", with_step(output="meta", measures=[], meta=prov))
    ok(with_step(output="meta", meta=prov, perimeter={"op": "set", "name": "top_client"}))
    ok(with_step(output="meta", measures=[], meta={**prov, "target": {"turn": -1}}))
    ok(
        with_step(
            output="meta",
            measures=[],
            meta={"source": "alerts"},
            perimeter={"op": "set", "name": "top_client"},
        )
    )


def test_qv21():
    d = lambda t: with_step(output="definicion", measures=[], definition={"term": t})  # noqa: E731
    ok(d("B2B"))
    ok(d("Not Assigned"))
    ok(d("Sub-CG"))
    bad("QV-21", d("Zorglub"))
    bad("QV-21", with_step(output="definicion", measures=[]))
    ok(d("m1"), mctx(MentionInfo("m1", "metric", "B2B")))
    bad("QV-21", d("m1"), mctx(MentionInfo("m1", "glossary", "Zorglub")))


def test_qv22_sin_fuente_only_when_the_catalog_proves_it():
    ns = lambda **n: with_step(output="sin_fuente", measures=[], no_source=n)  # noqa: E731
    ok(ns(reason="topic", topic="pipeline"))
    bad("QV-22", ns(reason="topic"))
    bad("QV-22", with_step(output="sin_fuente", measures=[]))
    bad("QV-22", with_step(no_source={"reason": "topic", "topic": "pipeline"}))
    ok(with_step(output="sin_fuente", time={"period": "other"}, no_source={"reason": "period"}))
    bad("QV-22", ns(reason="period"))
    combo = with_step(
        output="sin_fuente",
        measures=[{"key": "Total Backlog", "vs": {"base": "plan", "form": "abs"}}],
        no_source={"reason": "measure_combo"},
    )
    ok(combo)
    bad(
        "QV-22",
        with_step(
            output="sin_fuente",
            measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
            no_source={"reason": "measure_combo"},
        ),
    )
    # "no hay filas sin asignar": an entity the catalog resolves cannot be declared without source
    ent = ns(reason="entity", mention="m1")
    ok(ent, mctx(MentionInfo("m1", "client", "Zzz", resolution="none")))
    bad("QV-22", ent, mctx(MentionInfo("m1", "client", "Not Assigned", resolution="exact")))
    bad("QV-22", ent)  # no evidence, no permission
    met = ns(reason="metric", mention="m1")
    ok(met, mctx(MentionInfo("m1", "metric", "Contract CI Forecast")))  # refused column
    bad("QV-22", met, mctx(MentionInfo("m1", "metric", "Revenue")))
    ok(ns(reason="unit"), ValidationContext(unit_conflict=True))
    bad("QV-22", ns(reason="unit"))


def test_qv23():
    cl = lambda **c: with_step(output="aclarar", measures=[], clarify=c)  # noqa: E731
    best = MentionInfo("m1", "metric", None, ambiguity="mejor_cliente")
    ok(cl(slot="metric", mention="m1"), mctx(best, clarify_allowed=frozenset({"metric"})))
    bad("QV-23", cl(slot="metric", mention="m1"), mctx(best, clarify_allowed=frozenset({"perimeter"})))
    # an ambiguity with a default is answered with the assumption, not asked
    bad(
        "QV-23",
        cl(slot="reading", mention="m1"),
        mctx(MentionInfo("m1", "dim_value", "X", ambiguity="portugal")),
    )
    bad("QV-23", with_step(output="aclarar", measures=[]))
    bad("QV-23", with_step(clarify={"slot": "metric"}))


def test_qv24():
    plan = {"type": "refusal", "policy": "injection"}
    ok(plan, ValidationContext(guard_signal="injection"))
    ok(plan, mctx(MentionInfo("m1", "refusal_cue", "ignore previous")))
    bad("QV-24", plan)
    bad("QV-24", plan, mctx(MentionInfo("m1", "client", "X")))


# ---- QV-25
def atoms(n):
    return [
        {"op": "set", "name": s} for s in ("small_accounts", "not_assigned", "top_client", "mid_market")[:n]
    ]


def test_qv25():
    ok(with_step(perimeter={"op": "union", "args": atoms(3)}))  # 7 terms
    bad("QV-25", with_step(perimeter={"op": "union", "args": atoms(4)}))  # 15 terms
    ok(with_step(perimeter={"op": "not", "arg": {"op": "set", "name": "small_accounts"}}))
    ok(with_step(perimeter={"op": "intersect", "args": atoms(4)}))
    s = lambda i: {**step(), "id": f"s{i}", "perimeter": {"op": "union", "args": atoms(3)}}  # noqa: E731
    bad("QV-25", {"type": "query", "steps": [s(1), s(2), s(3), s(4)], "show": ["s4"]})  # 28 requests
    assert (
        perimeter_terms(
            parse_turn_plan(with_step(perimeter={"op": "union", "args": atoms(2)})).steps[0].perimeter
        )
        == 3
    )


# ---- QV-26 / QV-27
def test_qv26():
    focus = parse_turn_plan(q())
    p = {"type": "patch", "ops": [{"op": "swap", "new": "m1"}]}
    blk = MentionInfo("m1", "block", "responsable_block")
    ok(p, mctx(blk, focus=focus, focus_atom_types=frozenset({"block"})))
    bad("QV-26", p, mctx(blk))  # no previous conversation
    bad("QV-26", p, mctx(blk, focus=focus, focus_atom_types=frozenset({"client"})))
    ok({"type": "patch", "ops": [{"op": "set_output", "output": "ranking"}]}, ValidationContext(focus=focus))
    bad("QV-26", {"type": "patch", "ops": [{"op": "set_output", "output": "ranking"}]})


def test_qv27_patched_query_is_validated_again():
    focus = parse_turn_plan(q())
    patch = {"type": "patch", "ops": [{"op": "set_output", "output": "ranking"}]}

    def apply(good: bool):
        def f(f_, p_):
            plan = copy.deepcopy(
                q(step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}] if good else []))
            )
            return parse_turn_plan(plan)

        return f

    ok(patch, ValidationContext(focus=focus, apply_patch=apply(True)))
    got = validate(patch, CAT, ValidationContext(focus=focus, apply_patch=apply(False)))
    assert got and got[0].code == "QV-27" and "QV-12" in got[0].message_es


# ---- QV-28 / QV-29
def test_qv28():
    def ranking(**m):
        return with_step(output="ranking", group_by=[{"kind": "dim", "name": CLIENT}], materiality=m)

    ok(ranking(exclude_small_accounts="yes"))
    ok(
        ranking(exclude_small_accounts="no"),
        mctx(MentionInfo("m1", "materiality_cue", "include_small_accounts"), nums=[]),
    )
    bad("QV-28", ranking(exclude_small_accounts="no"))
    bad("QV-28", ranking(exclude_small_accounts="no"), mctx(MentionInfo("m1", "courtesy", ignorable=True)))
    bad(
        "QV-28",
        {
            "type": "patch",
            "ops": [{"op": "set_materiality", "materiality": {"exclude_small_accounts": "no"}}],
        },
        ValidationContext(focus=parse_turn_plan(q())),
    )


def test_qv29():
    s1 = step(output="meta", meta={"source": "alerts"})
    s2 = {
        "id": "s2",
        "output": "ranking",
        "measures": [REV],
        "group_by": [{"kind": "dim", "name": CLIENT}],
        "condition": {"op": "in", "ref": {"turn": 0, "step": "s1"}},
    }
    ok(q(s1, s2))  # s1 is used by s2, s2 is the default (last) visible
    ok(q(s1, s2, show=["s1", "s2"]))
    bad("QV-29", q(s1, s2, show=["s3"]))
    bad("QV-29", q(s1, {**s2, "condition": None}))  # s1 is neither shown nor used
    bad("QV-29", q(s1, s2, show=["s2", "s2"]))


def test_validate_returns_all_errors_of_the_first_failing_rule():
    got = validate(with_step(measures=[{"key": "Nope1"}, {"key": "Nope2"}]), CAT)
    assert [e.code for e in got] == ["QV-02", "QV-02"]
    assert got[0].path == "steps[0].measures[0].key" and got[1].path == "steps[0].measures[1].key"


def test_query_type_is_exported_and_roundtrips():
    assert isinstance(parse_turn_plan(q()), Query)
