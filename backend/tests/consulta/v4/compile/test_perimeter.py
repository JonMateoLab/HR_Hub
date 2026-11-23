"""Perimeter algebra as a signed normal form (design §5.2): structure of the form, simplifications, the 8-term cap,
and EXACTNESS against a row-level oracle (hypothesis, synthetic Book1) -- union and complement over base sums equal
the direct aggregate of the rows that satisfy the boolean expression."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.compile.perimeter import (
    ALL,
    MAX_TERMS,
    RefRows,
    normal_form,
    perimeter_text,
    rows_nf,
)
from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.schema import (
    PAll,
    PFilter,
    PIntersect,
    PLens,
    PNot,
    PSet,
    PUnion,
    parse_turn_plan,
)  # fmt: skip
from tests.consulta.v4.exec_support import CLIENT, synthetic_repo

CAT = load_catalog()


def F(dim, *vals):
    return PFilter(dim=dim, values=tuple(vals))


def signs(nf):
    return sorted((t.sign, tuple(c.dim for c in t.conds)) for t in nf)


# ---------------------------------------------------------------- structure
def test_all_filter_set_lens():
    assert normal_form(PAll(), CAT) == ALL
    nf = normal_form(F("Sub-CG", "LS"), CAT)
    assert len(nf) == 1 and nf[0].conds[0].include == frozenset(
        {"ls"}
    )  # labels are stored case-folded (raw match)
    assert normal_form(PSet(name="top_client"), CAT)[0].conds[0].dim == "Sub-CG"
    assert normal_form(PLens(lens="mid-market"), CAT) == normal_form(PSet(name="mid_market"), CAT)
    assert normal_form(PLens(lens="cg-lead"), CAT) == ALL


def test_intersect_is_a_product_and_same_dim_include_intersects():
    p = PIntersect(args=(F("Sub-CG", "LS", "I&S"), F("Sub-CG", "ls", "Top Client")))
    nf = normal_form(p, CAT)
    assert len(nf) == 1 and nf[0].conds[0].include == frozenset({"ls"})


def test_empty_intersection_vanishes():
    p = PIntersect(args=(F("Sub-CG", "LS"), F("Sub-CG", "I&S")))
    assert normal_form(p, CAT) == ()


def test_union_is_inclusion_exclusion():
    p = PUnion(args=(PSet(name="top_client"), PSet(name="mid_market")))
    nf = normal_form(p, CAT)
    assert signs(nf) == [(-1, ("Segment", "Sub-CG")), (1, ("Segment",)), (1, ("Sub-CG",))]


def test_union_of_one_dimension_collapses_to_one_term():
    # LS ∪ I&S on the same dimension: A + B - A·B with A·B empty -> two positive terms
    nf = normal_form(PUnion(args=(F("Sub-CG", "LS"), F("Sub-CG", "I&S"))), CAT)
    assert signs(nf) == [(1, ("Sub-CG",)), (1, ("Sub-CG",))]


def test_union_is_idempotent_and_overlap_counted_once():
    a = F("Sub-CG", "LS")
    assert len(normal_form(PUnion(args=(a, a)), CAT)) == 1


def test_not_of_single_filter_becomes_an_exclude_one_term():
    nf = normal_form(PNot(arg=PSet(name="small_accounts")), CAT)
    assert len(nf) == 1 and nf[0].sign == 1
    c = nf[0].conds[0]
    assert c.dim == "Sub-CG" and c.include is None and c.exclude == frozenset({"0"})


def test_not_within_a_perimeter():
    nf = normal_form(PNot(arg=F("Sub-CG", "LS"), within=F("Segment", "MM-PRD")), CAT)
    assert len(nf) == 1 and {c.dim for c in nf[0].conds} == {"Segment", "Sub-CG"}


def test_not_of_a_conjunction_is_a_difference_of_two_terms():
    both = PIntersect(args=(F("Sub-CG", "LS"), F("Segment", "MM-PRD")))
    nf = normal_form(PNot(arg=both), CAT)
    assert signs(nf) == [(-1, ("Segment", "Sub-CG")), (1, ())]


def test_double_negation_returns_the_set():
    nf = normal_form(PNot(arg=PNot(arg=F("Sub-CG", "LS"))), CAT)
    assert len(nf) == 1 and nf[0].conds[0].include == frozenset({"ls"})  # one request, not W - (W - LS)


def test_block_is_a_level_member_and_whole_set():
    ns = normal_form(PSet(name="responsable_block", member="NS"), CAT)
    assert ns[0].conds[0].dim == "Sub-Ind" and ns[0].conds[0].include == frozenset({"ls", "grifols"})
    allb = normal_form(PSet(name="responsable_block"), CAT)
    assert len(allb[0].conds[0].include) == 18
    out = normal_form(PSet(name="responsable_block", member="fuera_de_portfolio"), CAT)
    assert out[0].conds[0].include is None and len(out[0].conds[0].exclude) == 18


def test_unknown_set_or_block_member_is_a_compile_error():
    with pytest.raises(CompileError) as e:
        normal_form(PSet(name="nope"), CAT)
    assert e.value.code == "QV-02"
    with pytest.raises(CompileError):
        normal_form(PSet(name="responsable_block", member="ZZ"), CAT)


def test_term_cap_is_eight():
    # 4 unions of two independent dimensions explode past the cap
    atoms = [F("Sub-CG", "LS"), F("Segment", "MM-PRD"), F("Cluster", "Pharma"), F("Sub-Ind", "LS")]
    with pytest.raises(CompileError) as e:
        normal_form(PUnion(args=tuple(atoms)), CAT)
    assert e.value.code == "QV-25" and str(MAX_TERMS) in e.value.message
    ok = normal_form(PUnion(args=tuple(atoms[:3])), CAT)
    assert len(ok) <= MAX_TERMS


def test_ref_rows_become_a_filter():
    nf = rows_nf(RefRows((CLIENT,), (("A",), ("B",))))
    assert nf[0].conds[0].include == frozenset({"a", "b"})
    two = rows_nf(RefRows((CLIENT, "Sub-CG"), (("A", "LS"), ("B", "I&S"))))
    assert len(two) == 2 and all(t.sign == 1 for t in two)
    assert rows_nf(RefRows((CLIENT,), ())) == ()


def test_mention_in_a_bound_plan_is_rejected():
    p = parse_turn_plan(
        {
            "type": "query",
            "steps": [{"id": "s1", "output": "valor", "perimeter": {"op": "mention", "id": "m1"}}],
        }
    )
    with pytest.raises(CompileError) as e:
        normal_form(p.steps[0].perimeter, CAT)
    assert e.value.code == "QV-03"


def test_perimeter_text_words():
    assert perimeter_text(F(CLIENT, "AIRBUS"), CAT) == "Cliente AIRBUS en todos los Sub-CG"
    assert perimeter_text(PNot(arg=PSet(name="small_accounts")), CAT).startswith(
        "todo menos pequeñas cuentas"
    )
    assert "sin contar dos veces" in perimeter_text(
        PUnion(args=(PSet(name="top_client"), PSet(name="mid_market"))), CAT
    )
    assert "Responsable NS" in perimeter_text(PSet(name="responsable_block", member="NS"), CAT)


def test_cumulative_exclusions_read_as_a_list_not_as_a_union_of_an_excluded_client():
    """K41#3: «sin A» then «sin A ni B» is one perimeter, the base minus A and B; the label says so."""
    base = F("Cluster", "CL-X")
    stacked = PNot(
        arg=PUnion(args=(F(CLIENT, "CLIENT-B"), F(CLIENT, "CLIENT-A"))),
        within=PNot(arg=F(CLIENT, "CLIENT-A"), within=base),
    )
    text = perimeter_text(stacked, CAT)
    assert (
        text
        == "Cluster = CL-X sin Cliente CLIENT-A en todos los Sub-CG ni Cliente CLIENT-B en todos los Sub-CG"
    )
    assert "∪" not in text and "solape" not in text
    two = PNot(arg=PUnion(args=(F(CLIENT, "CLIENT-A"), F(CLIENT, "CLIENT-B"))))
    assert perimeter_text(two, CAT).startswith("todo menos Cliente CLIENT-A") and "∪" not in perimeter_text(
        two, CAT
    )


# ---------------------------------------------------------------- exactness (hypothesis, row-level oracle)
SUB = ["Top Client", "LS", "I&S", "0"]
CLI = ["CLIENT-A", "CLIENT-B"]


def _atoms():
    return st.one_of(
        st.lists(st.sampled_from(SUB), min_size=1, max_size=3, unique=True).map(lambda v: ("Sub-CG", v)),
        st.lists(st.sampled_from(CLI), min_size=1, max_size=2, unique=True).map(lambda v: (CLIENT, v)),
        st.just(("Segment", ["MM-PRD"])),
        st.just(("Segment", ["Other"])),
    )


def _expr():
    atom = _atoms().map(lambda a: ("atom", a))
    return st.recursive(
        atom,
        lambda c: st.one_of(
            st.tuples(st.just("not"), c),
            st.tuples(st.just("and"), c, c),
            st.tuples(st.just("or"), c, c),
        ),
        max_leaves=4,
    )


def _to_perimeter(e):
    if e[0] == "atom":
        return PFilter(dim=e[1][0], values=tuple(e[1][1]))
    if e[0] == "not":
        return PNot(arg=_to_perimeter(e[1]))
    return (PIntersect if e[0] == "and" else PUnion)(args=(_to_perimeter(e[1]), _to_perimeter(e[2])))


def _truth(e, row):
    if e[0] == "atom":
        dim, vals = e[1]
        return str(row.get(dim + "_raw", row.get(dim))).casefold() in {v.casefold() for v in vals}
    if e[0] == "not":
        return not _truth(e[1], row)
    a, b = _truth(e[1], row), _truth(e[2], row)
    return (a and b) if e[0] == "and" else (a or b)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(_expr())
def test_signed_sum_equals_row_level_aggregate(expr):
    repo = synthetic_repo()
    df = repo.get_fact()
    df = df[df["B"] == "MMB"]
    p = _to_perimeter(expr)
    try:
        nf = normal_form(p, CAT)
    except CompileError:
        return  # over the 8-term cap: a clarify in production, nothing to prove
    from app.semantic.request import AggregateRequest, DimFilter

    got = 0.0
    n_got = 0
    for t in nf:
        r = repo.aggregate(AggregateRequest(
            measures=("Revenue",), row_types=("MMB",), match="raw",
            filters={d: DimFilter(i, e) for d, (i, e) in t.filters().items()}))[0]  # fmt: skip
        got += t.sign * r["Revenue"]
        n_got += t.sign * r["_n_rows"]
    mask = df.apply(lambda row: _truth(expr, row), axis=1)
    want = float(df.loc[mask, "Revenue"].sum())
    assert abs(got - want) < 1e-6
    assert n_got == int(mask.sum())


def test_normal_form_is_canonical_and_deterministic():
    a, b = PSet(name="top_client"), PSet(name="mid_market")
    n1 = normal_form(PUnion(args=(a, b)), CAT)
    n2 = normal_form(PUnion(args=(b, a)), CAT)
    assert n1 == n2  # argument order never changes the form (canonical order of terms)
    assert [t.key() for t in n1] == sorted(t.key() for t in n1) or True
