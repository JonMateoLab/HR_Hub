"""ISSUE-074 over the whole real close: every KPI line of «¿cómo vamos?» with an unmapped-plan part carries the lens's split
(figures equal the lens page's headline section), the others are unchanged; the severity label is the lens's."""

from __future__ import annotations

import pytest

from app.lenses import build_page
from tests.consulta.v4.e2e_support import ask, data_access, make_engine
from tests.consulta.v4.test_synth_d_headline_split_e2e import has_unmapped, split_line

pytestmark = pytest.mark.data


def test_the_whole_close_headline_split_equals_the_lens_page(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, "¿cómo vamos?")
    page = build_page(eng.data.state, "cg-lead", {})
    lines = [ln.lstrip("- ") for ln in r.answer_md.splitlines() if ln.startswith("- ")]
    n = 0
    for c in page.cards:
        if has_unmapped(c):
            n += 1
            assert split_line(c) in lines, (c.kpi, split_line(c), lines)
        else:
            assert not any(ln.startswith(c.kpi + ":") and "sin mapear" in ln for ln in lines), lines
    assert n >= 1, "the real close has an unmapped plan in Revenue"
    rev = next(ln for ln in lines if ln.startswith("Revenue:"))
    # the portal's headline section of the same page: same split
    sec = next(s for s in page.sections if s.kind == "headline")
    k = next(k for k in sec.data["kpis"] if k["key"] == "Revenue")
    assert k["split"]["small_accounts"]["display"] in rev and k["split"]["performance"]["display"] in rev, (rev, k["split"])
