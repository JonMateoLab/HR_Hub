"""Drill / alert rows come from repo.aggregate / repo.rows, not from the full fact (ADR-0024 follow-up).

SYNTHETIC data. TRACE: ADR-0024; FR-07
"""

from __future__ import annotations

from app.api import drill as DR
from app.api import lenses as L
from app.api import nodes as N
from app.engine.views import resolve, walk


def test_node_rows_page_equals_fact_rows_and_grouped_sums_add_up(synthetic_state):
    s = synthetic_state
    d = s.current()
    fact = s.repo.get_fact(d.load_id)
    built = L.build_lens(s, "cg-lead", {})
    for p in built.parts:
        rv = resolve(p.view, s.defs)
        cols = DR.needed_columns(rv)
        for node in walk(p.root):
            old = N.node_rows(fact, p.view, s.defs, node.path, {})
            new = N.node_rows_page(s.repo, d.load_id, p.view, s.defs, node.path, {}, cols)
            assert len(old) == len(new)
            assert DR.page_rows(old, cols, 1, 50) == DR.page_rows(new, cols, 1, 50)
            g = N.node_grouped(s.repo, d.load_id, p.view, s.defs, node.path, {}, ["Service Group"])
            assert abs(g["Revenue"].sum() - node.sums["Revenue"]) < 1e-6


def test_alerts_do_not_materialise_the_fact(synthetic_state):
    s = synthetic_state
    for lid in L.load_lenses():
        L.build_lens(s, lid, {})
    assert s.current()._fact is None
