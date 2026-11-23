"""D-AMBIG on the REAL close (ISSUE-134; revised by D-AMBIG 2, ISSUE-154: `test_ambig2_data.py` has the names answered by precedence): every name the lexicon holds in MORE THAN ONE dimension asks (before the translator) when no reading is clearly the usual one, and is answered otherwise.
The names are found from the lexicon itself (no list written by hand), so a new load with a new name is covered."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.resolve import _defaults as D
from app.agents.consulta.v4.resolve.lexicon import phrase_key
from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

pytestmark = pytest.mark.data


def multi_dimension_names(lex) -> dict[str, dict[str, str]]:
    """question-form of a name -> {dimension key: source} for every name (one lexicon phrase) held by two or more DIMENSIONS the user
    could mean. Left out on purpose: the PRD's industry FIELDS (K-058: a fallback reading, D-INDUSTRIA owns them) and a curated
    named set (Top Client, Mid Market, Not Assigned: the catalog defines the name, it is one thing)."""
    out: dict[str, dict[str, str]] = {}
    for key, es in lex.index.items():
        if any(e.mtype == "set" for e in es):
            continue
        dims: dict[str, str] = {}
        for e in es:
            b = e.binding
            if e.mtype == "client" or e.source.startswith("client"):
                dims.setdefault("cliente", e.source)
            elif b.kind == "filter" and b.dim and b.dim not in D.INDUSTRY_FIELD_DIMS and e.mtype == "dim_value":
                dims.setdefault(b.dim, e.source)
            elif b.kind == "set" and b.name == "responsable_block" and e.mtype == "block":
                dims.setdefault("bloque", e.source)
        if len(dims) < 2:
            continue
        forms = [e.label for e in es] + [" ".join(key).upper()]  # the name as a user writes it («IE», «Operations», «NS»)
        out[next(f for f in forms if phrase_key(f) == key)] = dims
    return out


def test_the_close_has_names_in_more_than_one_dimension(real_tools):
    names = multi_dimension_names(make_engine(data_access(real_tools)).lexicon())
    assert len(names) >= 10, sorted(names)


def test_every_multi_dimension_name_asks_or_is_read_as_the_same_figures(real_tools):
    """A name asks when no reading is clearly the usual one (Cluster / MM-Cluster, a dimension the precedence does not rank); otherwise
    it goes on (to the translator here) with the usual reading declared. Never a third outcome, and a good share of the names do ask."""
    names = multi_dimension_names(make_engine(data_access(real_tools)).lexicon())
    asked, went_on, odd = [], [], []
    for label in sorted(names):
        if ". " in label:  # «Eng. Serv. & Log»: the dot splits the name before the dimension rule (an open reader gap, not D-AMBIG)
            continue
        try:
            r = ask(make_engine(data_access(real_tools)), f"Revenue de {label}")
        except ReplayMiss:  # the translator was reached: the readings agree
            went_on.append(label)
            continue
        if r.meta.get("outcome") == "clarify" and "como " in r.answer_md.splitlines()[0]:
            asked.append(label)
        else:
            odd.append((label, r.meta.get("outcome")))
    assert not odd, odd
    assert asked and went_on, (asked, went_on)


@pytest.mark.parametrize("label", ["Transportation", "Operations"])  # no usual reading: Cluster / MM-Cluster and a dimension the precedence does not rank (Accenture Edge has one since the quinta tanda)
def test_the_names_of_the_holdout_ask(real_tools, label):
    r = ask(make_engine(data_access(real_tools)), f"¿cómo va {label}?")
    assert r.meta["outcome"] == "clarify" and "como " in r.answer_md.splitlines()[0], r.answer_md
    assert len(r.meta["clarify_options"]) >= 2


def test_accenture_edge_is_answered_as_the_segment_classification_and_declared(real_tools):
    """Decision of the controller 2026-11-05 (quinta tanda): the segmentation columns have a usual reading (ISSUE-168), no longer asked."""
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve
    from tests.consulta.v4.e2e_support import REV, mention, q1, s

    eng = make_engine(data_access(real_tools))
    lex = eng.lexicon()
    m = next(x for x in resolve(normalize("¿cómo va Accenture Edge?", lex), lex).mentions if x.type == "dim_value" and not x.weak)
    r = ask(eng, "¿cómo va Accenture Edge?", q1(s(measures=[REV], perimeter=mention(m.id))))
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
    assert "Leído como" in r.answer_md and "Segment Classification-NEW" in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["Revenue de la clasificación de segmento Accenture Edge", "Revenue del cluster Transportation", "Revenue de Transportation en Mid Market", "Revenue del país Portugal"])
def test_a_named_dimension_does_not_ask_on_the_real_close(real_tools, q):
    try:
        r = ask(make_engine(data_access(real_tools)), q)
    except ReplayMiss:
        return
    assert not (r.meta.get("outcome") == "clarify" and "¿«" in r.answer_md.splitlines()[0]), r.answer_md
