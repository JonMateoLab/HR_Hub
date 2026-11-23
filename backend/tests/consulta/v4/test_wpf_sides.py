"""WP-F: a per-side meta answer («y alertas de cada uno» after a comparison). The alerts source scopes to ONE
lens / block / filter; the plan of a comparison's sides is a union of them. Each arm that can be scoped is read on its own
and the answer shows every side labelled; an arm that cannot be scoped makes the whole answer «no disponible» (a figure for
a perimeter the user did not ask for is never shown). No model is called."""

from __future__ import annotations

import re
import shutil

import pytest

from app.agents.consulta.v4.meta.model import Fig, Line, MetaData
from app.agents.consulta.v4.meta.scope import side_scopes
from app.agents.consulta.v4.outputs.meta import build_meta_sides
from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.schema import PAll, PFilter, PNot, PUnion
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s

CAT = load_catalog()


def test_side_scopes_of_a_union_of_scopable_arms():
    p = PUnion(args=(PFilter(dim="Sub-CG", values=("LS",)), PFilter(dim="Sub-CG", values=("CGS",))))
    sc = side_scopes(p, CAT)
    assert sc is not None and [x.filters for x in sc] == [{"Sub-CG": "LS"}, {"Sub-CG": "CGS"}]


def test_side_scopes_refuses_what_is_not_a_union_of_scopable_arms():
    ls = PFilter(dim="Sub-CG", values=("LS",))
    assert side_scopes(ls, CAT) is None  # not a union
    assert (
        side_scopes(PUnion(args=(ls, PNot(within=PAll(), arg=ls))), CAT) is None
    )  # one arm cannot be scoped
    assert side_scopes(PUnion(args=(ls, PAll())), CAT) is None  # «todo el cierre» is not a side


def _md(scope, n):
    f = lambda k, v: Fig(k, f"Alertas {k}", float(v), "count", str(v), f"meta.alerts?scope={scope}")  # noqa: E731
    head = Line(
        "meta.alerts.top",
        {
            "F_total": f("total", n),
            "F_alerta": f("alerta", 1),
            "F_revisar": f("revisar", n - 1),
            "perimetro": scope,
        },
    )
    return MetaData("alerts", scope, head, title="Alertas", request={"source": "alerts", "scope": scope})


def test_build_meta_sides_shows_every_side_labelled_with_its_own_facts():
    doc = build_meta_sides([_md("Side A", 4), _md("Side B", 7)], "load1")
    labels = set(doc.labels.values())
    assert any("Side A" in x for x in labels) and any("Side B" in x for x in labels)
    shown = [f.display for f in doc.facts]
    assert (
        shown.count("4") == 1 and shown.count("7") == 1 and len(doc.facts) == len({f.id for f in doc.facts})
    )
    assert all(f.provenance.request_hashes for f in doc.facts)
    assert "Side A" in doc.perimeter_text and "Side B" in doc.perimeter_text


def test_build_meta_sides_needs_figures_per_side():
    bare = MetaData("owners", "x", Line("meta.owners.top", {"perimetro": "x", "codigo": "BP"}))
    with pytest.raises(ValueError):
        build_meta_sides([bare, bare], "load1")


# ---------------------------------------------------------------- the conversation on the real close
@pytest.fixture(scope="module")
def eng(real_tools):
    from app.paths import REPORTS_DIR

    d = data_access(real_tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPORTS_DIR / "reconciliation.json", d.state.reports_dir / "reconciliation.json")
    return make_engine(d)


def _compare(eng):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    q = "compara top clients y mid market en revenue"
    lex = eng.lexicon()
    ids = [m.id for m in resolve(normalize(q, lex), lex).mentions if m.type == "set"]
    plan = q1(s("comparar", measures=[REV], sides={"perimeters": [{"op": "mention", "id": i} for i in ids]}))
    return ask(eng, q, plan)


def _numbers(md: str) -> list[str]:
    return re.findall(r"\d+", md)


@pytest.mark.data
def test_c24_alerts_of_each_side_show_both_sides_and_match_each_side_asked_alone(eng):
    r1 = _compare(eng)
    r = ask(eng, "y alertas de cada uno", None, state=r1.meta["state_json"])
    assert r.meta["outcome"] == "verified", (r.meta["outcome"], r.answer_md)
    assert "Top Client" in r.answer_md and "Mid Market" in r.answer_md, r.answer_md
    assert "no está disponible" not in r.answer_md and "no se puede acotar" not in r.answer_md
    # oracle: the same alerts asked for one side alone give the same count the side shows
    for side, q in (
        ("Top Client", "¿Qué alertas hay en top client?"),
        ("Mid Market", "¿Qué alertas hay en mid market?"),
    ):
        alone = ask(eng, q)
        assert alone.meta["outcome"] == "verified", (q, alone.answer_md)
        first = _numbers(alone.answer_md)[0]
        line = next(x for x in r.answer_md.splitlines() if side in x and "alertas" in x.lower())
        assert first in _numbers(line), (side, line, alone.answer_md)


@pytest.mark.data
def test_a_source_with_no_figures_per_side_stays_unavailable_never_half_an_answer(eng):
    """`owners` answers with text, not figures: per side it cannot be shown together, so it says so (logged)."""
    from app.agents.consulta.v4.policy.answers import meta_answer
    from app.agents.consulta.v4.qpl.schema import MetaSpec, Step

    cat = load_catalog()
    union = PUnion(args=(PFilter(dim="Sub-CG", values=("LS",)), PFilter(dim="Sub-CG", values=("CGS",))))
    step = Step(id="s1", output="meta", meta=MetaSpec(source="owners"), perimeter=union)
    ta = meta_answer(step, eng.data, cat, load_id=eng.lexicon().load_id, period_label="Sep")
    assert ta.outcome == "unavailable" and ta.rule == "UN-META"


# ---------------------------------------------------------------- data outputs per side, and a step is never dropped silently
def _set_ids(eng, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    return [m.id for m in resolve(normalize(q, lex), lex).mentions if m.type == "set"]


@pytest.mark.data
def test_valor_per_side_shows_one_labelled_result_per_side(eng):
    q = "revenue de top clients y de mid market, cada uno"
    a, b = _set_ids(eng, q)
    steps = [
        s("valor", sid=f"s{k}", measures=[REV], perimeter={"op": "mention", "id": m})
        for k, m in ((1, a), (2, b))
    ]
    r = ask(eng, q, {"type": "query", "steps": steps, "show": ["s1", "s2"]})
    assert r.meta["outcome"] == "verified", r.answer_md
    assert (
        r.answer_md.count("Revenue de ") == 2 and "Top Client" in r.answer_md and "Mid Market" in r.answer_md
    )
    assert "*Perímetro: Top Client" in r.answer_md and "*Perímetro: Mid Market" in r.answer_md


@pytest.mark.data
def test_a_data_step_shown_with_a_meta_step_is_not_dropped_silently(eng):
    q = "revenue de top clients y alertas de mid market"
    a, b = _set_ids(eng, q)
    steps = [
        s("valor", sid="s1", measures=[REV], perimeter={"op": "mention", "id": a}),
        s("meta", sid="s2", meta={"source": "alerts"}, perimeter={"op": "mention", "id": b}),
    ]
    from tests.consulta.v4.test_wph_show import ask_no_retry

    r = ask_no_retry(eng, q, {"type": "query", "steps": steps, "show": ["s1", "s2"]})
    shows_both = "Top Client" in r.answer_md and "Mid Market" in r.answer_md
    assert shows_both or r.meta["outcome"] != "verified", r.answer_md
