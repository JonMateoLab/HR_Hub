"""bind.py: every §3.4 example (and the bank cases) bound from a mention table built by the REAL reader."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.qpl.bind import BindError, BoundTurn, bind
from app.agents.consulta.v4.qpl.schema import PFilter, PIntersect, PSet, Query
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.translate.seeds import BANK_SEEDS, SEEDS

ALL = SEEDS + BANK_SEEDS


def table(lex, q):
    return resolve(normalize(q, lex), lex)


@pytest.mark.parametrize("seed", ALL, ids=[s.id for s in ALL])
def test_seed_binds_and_bound_plan_has_no_unbound_node(seed, lex, cat):
    b = bind(seed.plan_json, table(lex, seed.question), cat, seed.ctx)
    dumped = b.plan.model_dump_json()
    assert '"op":"mention"' not in dumped.replace(" ", "")  # QV-03 at the bound level
    assert '"number"' not in dumped or '"number":null' in dumped.replace(" ", "")
    # round trip: what is cached is what comes back
    again = BoundTurn.model_validate_json(b.model_dump_json())
    assert again == b and again.bound_hash == b.bound_hash and again.plan_hash == b.plan_hash


def test_entity_label_comes_from_the_reader_not_the_llm(lex, cat):
    s = next(x for x in SEEDS if x.id == "E01")
    p = bind(s.plan_json, table(lex, s.question), cat).plan
    assert isinstance(p, Query)
    per = p.steps[0].perimeter
    assert isinstance(per, PFilter) and per.values == ("AIRBUS GROUP",)


def test_thresholds_are_in_engine_units(lex, cat):
    s = next(x for x in SEEDS if x.id == "E04")
    st = bind(s.plan_json, table(lex, s.question), cat).plan.steps[0]
    cmp_cci, cmp_rev = st.condition.args
    assert (cmp_cci.threshold.value, cmp_cci.threshold.unit) == (0, "ratio")
    assert (cmp_rev.threshold.value, cmp_rev.threshold.unit) == (1000.0, "k$")  # 1 M$ -> 1000 k$
    s5 = next(x for x in SEEDS if x.id == "E05")
    t5 = bind(s5.plan_json, table(lex, s5.question), cat).plan.steps[0].condition.threshold
    assert (t5.value, t5.unit) == (6, "months")


def test_currency_mismatch_is_a_qv07_never_a_conversion(lex, cat):
    q = "¿Qué clientes tienen más de 100 k€ de revenue?"
    t = table(lex, q)
    num = t.numbers[0].id
    plan = {"type": "query", "steps": [{"id": "s1", "output": "ranking", "measures": [{"key": "Revenue"}],
            "group_by": [{"kind": "dim", "name": "Master Client Level 1 Name"}],
            "condition": {"op": "cmp", "measure": {"key": "Revenue"}, "cmp": ">", "threshold": {"number": num}}}]}  # fmt: skip
    with pytest.raises(BindError) as e:
        bind(plan, t, cat)
    assert {x.code for x in e.value.errors} == {"QV-07"}


def test_the_llm_cannot_write_a_label_or_a_figure(lex, cat):
    t = table(lex, "¿Cómo va Airbus frente al plan?")
    pf = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}],
          "perimeter": {"op": "filter", "dim": "Master Client Level 1 Name", "values": ["AIRBUS GROUP"]}}]}  # fmt: skip
    with pytest.raises(BindError):
        bind(pf, t, cat)  # QV-01: PFilter is not in the TurnPlan schema the model gets


def test_ambiguous_mention_without_reading_is_cl_amb_and_reading_picks(lex, cat):
    t = table(lex, "¿Cómo va Transportation?")
    base = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}],
            "perimeter": {"op": "mention", "id": "m1"}}]}  # fmt: skip
    m = t.mentions[0]
    assert m.ambiguous and m.default_reading  # the catalog's policy decides: bind follows it, and says so
    b = bind(base, t, cat)
    assert b.assumptions and "Transportation" in b.assumptions[0]
    base["steps"][0]["perimeter"]["reading"] = "r2"
    per = bind(base, t, cat).plan.steps[0].perimeter
    assert isinstance(per, PIntersect)  # MM-Cluster + Segment = MM-PRD travel together
    assert {a.dim for a in per.args} == {"MM-Cluster", "Segment"}
    base["steps"][0]["perimeter"]["reading"] = "r9"
    with pytest.raises(BindError):
        bind(base, t, cat)


def test_block_and_named_set_atoms(lex, cat):
    s = next(x for x in SEEDS if x.id == "E05")
    per = bind(s.plan_json, table(lex, s.question), cat).plan.steps[0].perimeter
    assert isinstance(per, PSet) and (per.name, per.member) == ("responsable_block", "AG")


def test_definition_term_mention_becomes_the_catalog_name(lex, cat):
    t = table(lex, "¿qué es el Missing Revenue?")
    ment = next(m for m in t.mentions if m.has("glossary") or m.type == "metric")
    plan = {"type": "query", "steps": [{"id": "s1", "output": "definicion", "definition": {"term": ment.id}}]}
    b = bind(plan, t, cat, check=False)
    assert b.plan.steps[0].definition.term and not b.plan.steps[0].definition.term.startswith("m")


def test_swap_keeps_the_id_and_carries_its_atom_in_the_side_table(lex, cat):
    s = next(x for x in SEEDS if x.id == "C2.2")
    b = bind(s.plan_json, table(lex, s.question), cat, s.ctx)
    assert [m.id for m in b.mentions] == ["m1"]
    assert b.mentions[0].perimeter == PSet(name="responsable_block", member="JMP")


def test_unit_lane_state_is_not_evidence_for_a_patch(lex, cat):
    s = next(x for x in SEEDS if x.id == "C1.2")
    with pytest.raises(BindError) as e:
        bind(s.plan_json, table(lex, s.question), cat, ValidationContext())
    assert e.value.errors[0].code == "QV-26"  # a patch needs a focus


def test_bound_hash_is_stable_across_runs(lex, cat):
    s = next(x for x in SEEDS if x.id == "E06")
    h = {bind(s.plan_json, table(lex, s.question), cat).bound_hash for _ in range(3)}
    assert len(h) == 1
    assert (
        json.loads(bind(s.plan_json, table(lex, s.question), cat).model_dump_json())["plan"]["type"]
        == "query"
    )
