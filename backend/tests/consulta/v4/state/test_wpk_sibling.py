"""Trait 3: a sibling swap («¿y CGS?», «¿y Portugal?», «¿y RTL?») changes only the member: the measures, the comparison with
the plan and its form stay. And a correction that cannot be applied is a finding of the plan, never an internal fault."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.state.helpers import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    atom_of,
    bound,
    convo,
    filt,
    m_dim,
    q,
)

CAT = load_catalog()


def swapped(text, member, measures):
    st = convo(bound("valor", measures=measures, perimeter=filt("Sub-CG", "LS")))
    m = m_dim("m1", member, "Sub-CG", member.upper())
    r = recognize_followup(q(text, m), st)
    assert r is not None and r.row == "swap", (text, r)
    atoms = {"m1": atom_of(m, filt("Sub-CG", member.upper()), "filter:Sub-CG")}
    return apply_patch(st.focus.query, r.plan, state=st, atoms=atoms, catalog=CAT).steps[0]


@pytest.mark.parametrize(
    "text,member", [("¿y CGS?", "CGS"), ("¿Y Portugal?", "Portugal"), ("¿y RTL?", "RTL")]
)
@pytest.mark.parametrize("measures", [[REV, REV_PLAN_ABS], [REV, REV_PLAN_ABS, REV_PLAN_PCT], [REV_PLAN_PCT]])
def test_k01_the_sibling_swap_keeps_the_measures_the_comparison_and_the_form(text, member, measures):
    out = swapped(text, member, measures)
    assert list(out.measures) == [type(out.measures[0]).model_validate(m) for m in measures]
    assert out.perimeter == filt_perimeter(member.upper())


def filt_perimeter(v):
    from tests.consulta.v4.state.helpers import parse_perimeter

    return parse_perimeter(filt("Sub-CG", v))
