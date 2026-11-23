"""Unit lane of the meta sources: perimeter scope, the `MetaData` -> `OutputDoc` contract and the meta recognisers."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.answer.templates import load_catalog as templates
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.meta.model import Column, Line, MetaData, Row, count, pct
from app.agents.consulta.v4.meta.scope import Scope, scope_of
from app.agents.consulta.v4.outputs.meta import build_meta
from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.schema import PAll, PFilter, PIntersect, PLens, PSet, PUnion
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.recognizers import recognize

CAT = load_catalog()


# ---------------------------------------------------------------- scope
@pytest.mark.parametrize(
    ("per", "expect"),
    [
        (PAll(), Scope("todo el cierre")),
        (PLens(lens="top-clients"), Scope("lente top-clients", lens="top-clients")),
        (PFilter(dim="Sub-CG", values=("LS",)), Scope("Sub-CG = LS", filters={"Sub-CG": "LS"})),
        (PSet(name="top_client"), Scope("Top Client", filters={"Sub-CG": "Top Client"})),
        (PSet(name="mid_market"), Scope("Mid Market (MM-PRD)", filters={"Segment": "MM-PRD"})),
    ],
)
def test_scope_of_what_the_portal_functions_take(per, expect):
    got = scope_of(per, CAT)
    assert (got.filters, got.lens, got.block, got.supported) == (
        expect.filters,
        expect.lens,
        expect.block,
        True,
    )


def test_scope_of_a_block_and_of_what_cannot_be_scoped():
    b = scope_of(PSet(name="responsable_block", member="JMP"), CAT)
    assert b.block == "JMP" and not b.filters
    assert (
        scope_of(PSet(name="responsable_block", member="fuera_de_portfolio"), CAT).block
        == "Fuera de portfolio"
    )
    two = PFilter(dim="Sub-CG", values=("LS", "CGS"))
    for p in (
        two,
        PUnion(args=(PFilter(dim="Sub-CG", values=("LS",)), PFilter(dim="Sub-CG", values=("CGS",)))),
    ):
        assert not scope_of(p, CAT).supported  # never widened to the whole close
    both = PIntersect(
        args=(PFilter(dim="Sub-CG", values=("LS",)), PFilter(dim="Segment", values=("MM-PRD",)))
    )
    assert scope_of(both, CAT).filters == {"Sub-CG": "LS", "Segment": "MM-PRD"}


# ---------------------------------------------------------------- MetaData -> OutputDoc
def sample() -> MetaData:
    req = "meta.test"
    a, b = count("a", "Alertas en ALERTA", 3, req), count("b", "Alertas en REVISAR", 1, req)
    p = pct("p", "Cuadre de Cluster", 0.9836, req, n_rows=1222)
    return MetaData(
        "alerts", "todo el cierre",
        Line("meta.alerts.headline", {"F_alerta": a, "F_revisar": b, "perimetro": "todo el cierre"}),
        (Line("meta.reconciliation.cause", {"hoja": "Cluster", "causa": "Reclasificación", "F_n": a}),),
        (Column("pct", "Cuadre", "%"),), (Row("Cluster", {"pct": p}),), title="Alertas",
    )  # fmt: skip


def test_build_meta_gives_facts_with_requests_and_a_table_of_fact_ids():
    od = build_meta(sample(), "load1", "Sep FY27")
    assert od.output == "meta" and len(od.facts) == len({f.id for f in od.facts})
    for f in od.facts:
        assert (
            f.provenance.request_hashes
            and f.provenance.load_id == "load1"
            and f.provenance.term_signs == (1,)
        )
    fid = od.data["table"]["rows"][0]["values"]["pct"]
    assert next(f for f in od.facts if f.id == fid).display == "98,36 %"
    assert od.labels and od.visual.meta_source == "alerts" and od.perimeter_text == "todo el cierre"


def test_the_same_figure_is_one_fact_and_the_hash_depends_on_the_request():
    a1, a2 = count("a", "X", 1, "meta.one"), count("a", "X", 1, "meta.two")
    md = MetaData(
        "alerts",
        "s",
        Line("meta.row", {"label": "x", "F_valor": a1}),
        (Line("meta.row", {"label": "y", "F_valor": a2}),),
    )
    od = build_meta(md, "l")
    assert (
        len(od.facts) == 2 and od.facts[0].provenance.request_hashes != od.facts[1].provenance.request_hashes
    )


def test_every_template_the_sources_use_exists():
    import re
    from pathlib import Path

    src = (Path(__file__).parents[4] / "app/agents/consulta/v4/meta/sources.py").read_text(encoding="utf-8")
    cat = templates()
    for tid in set(re.findall(r'"((?:meta|acciones)\.[a-z_]+\.[a-z_]+|acciones\.[a-z_]+)"', src)):
        assert tid in cat.templates, tid


# ---------------------------------------------------------------- recognisers
def rec(lexicon, q):
    nq = normalize(q, lexicon)
    return recognize(nq, resolve(nq, lexicon), lexicon)


@pytest.mark.parametrize(
    ("q", "source", "rule", "severity"),
    [
        ("¿Qué alertas hay en rojo en Life Sciences?", "alerts", None, None),
        ("alertas de top clients", "alerts", None, None),
        ("hay alerta de cci% vs año pasado?", "alerts", "cci-vs-lfy", None),
        ("con qué umbral salta la alerta de revenue vs plan?", "alert_rules", "rev-vs-plan", None),
        ("reglas de alerta", "alert_rules", None, None),
        ("cuadra el portal con el PRD oficial?", "reconciliation", None, None),
        ("qué hojas no llegan al 100 y por qué", "reconciliation", None, None),
        ("calidad del dato", "data_quality", None, None),
        ("¿de qué mes es el cierre cargado?", "load", None, None),
        ("missing rev que está ya recuperado o en revisión?", "missing_rev_tracking", None, None),
        ("quién lleva el bloque JMP? nombre y apellido", "owners", None, None),
    ],
)
def test_meta_recognisers_accept(lexicon, q, source, rule, severity):
    r = rec(lexicon, q)
    assert r and r.output == "meta" and (r.meta_source, r.rule) == (source, rule), (q, r)


@pytest.mark.parametrize(
    "q",
    [
        "¿qué alertas y cuánto cuadra?",  # two sources
        "quién lleva el negocio",  # owners without a block or Sub-CG named
        "alertas de LS y de CGS",  # two perimeters
        "las 3 alertas de LS",  # a number
        "¿qué hace el sistema?",
    ],
)
def test_meta_recognisers_reject(lexicon, q):
    r = rec(lexicon, q)
    assert r is None or r.output != "meta", (q, r)


@pytest.mark.parametrize(
    "q", ["¿Cuál es el mejor cliente?", "los peores clientes", "dime el top", "el top 3", "los mejores"]
)
def test_cl3_recogniser_asks_which_measure(lexicon, q):
    r = rec(lexicon, q)
    assert r and (r.output, r.slot, r.policy_rule) == ("aclarar", "metric", "CL-3"), (q, r)


@pytest.mark.parametrize(
    "q",
    [
        "el mejor cliente en Revenue",
        "los 3 clientes con más Revenue",
        "Revenue de LS",
        "los peores clientes frente al plan",
    ],
)
def test_cl3_recogniser_leaves_a_question_with_a_measure_alone(lexicon, q):
    r = rec(lexicon, q)
    assert r is None or r.output != "aclarar", (q, r)


@pytest.mark.parametrize(
    ("q", "topic"),
    [("dame el NPS de Airbus", "nps"), ("cuál es el EBIT", "ebit"), ("y el forecast?", "forecast"), ("cuánto pipeline tenemos para Q4?", "pipeline"),
     ("cual es el cci % del backlog?", "cci backlog"), ("cuanto overhead tenemos asignado", "overhead")],
)  # fmt: skip
def test_hn1_recogniser(lexicon, q, topic):
    r = rec(lexicon, q)
    assert r and (r.output, r.term, r.policy_rule) == ("sin_fuente", topic, "HN-1"), (q, r)


def test_hn2_recogniser_other_period_only(lexicon):
    r = rec(lexicon, "Revenue de octubre")
    assert r and r.policy_rule == "HN-2" and r.asked == "octubre"
    assert rec(lexicon, "Revenue de LS") is None


@pytest.mark.parametrize(
    "q", ["¿qué hago esta semana?", "qué llevo al comité esta semana? top 3 cosas", "ok y qué hago con eso"]
)
def test_actions_recogniser(lexicon, q):
    r = rec(lexicon, q)
    assert r and r.output == "acciones", (q, r)


def test_actions_recogniser_rejects_a_metric_question(lexicon):
    assert (
        rec(lexicon, "qué hago con el Revenue de LS") is None
        or rec(lexicon, "qué hago con el Revenue de LS").output != "acciones"
    )
