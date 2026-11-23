"""H5-1: the `derived_from` text of the catalog must reproduce the engine, variant by variant (DOMAIN-CHECK item 4).

The standard `X B/(W) Plan` IS `X - X Plan` (K-050). The `Operations` variant is a Book1 column of its own (K-015, the
Summary/SG sheets): Revenue -5.284,67 vs -5.372,28 standard (K-005), so it is NOT `X - X Plan` and the catalog must not
say so. The text checks run everywhere; the engine identity needs the real close (the synthetic Book1 has arbitrary B/(W)).
"""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.semantic import load_semantic_layer
from tests.consulta.v4.exec_support import VS, query, run, step

FAMILY = ("Sales", "Revenue")
_FORMULA = re.compile(r"^(?P<a>[\w ]+?) - (?P<b>[\w ]+?)(?:,| \(|;|$)")


def derived(col: str) -> str:
    return next(m.derived_from for m in load_semantic_layer().measures if m.column == col)


def engine(repo, x: str) -> dict[str, float]:
    """Total of X, X Plan and both B/(W) variants as the v3 engine computes them (one query, group sums)."""
    plan = query(
        step(
            measures=[
                {"key": x},
                {"key": f"{x} Plan"},
                {"key": x, "vs": VS("plan", "abs")},
                {"key": x, "vs": VS("plan", "abs"), "variant": "operations"},
            ]
        )
    )
    _ep, res = run(repo, plan)
    t = res.result(res.shown[-1]).total
    return {
        "x": t[x].value,
        "plan": t[f"{x} Plan"].value,
        "std": t[f"{x}@plan:abs"].value,
        "ops": t[f"{x}@plan:abs#ops"].value,
    }


@pytest.mark.parametrize("x", FAMILY)
def test_catalog_does_not_claim_operations_is_x_minus_plan(x):
    ops = derived(f"{x} B/(W) Plan Operations")
    assert not _FORMULA.match(ops), ops  # no «X - X Plan» head
    assert f"NO es {x} - {x} Plan" in ops  # says what it is NOT
    assert "pendiente de validar con el controller" in ops


@pytest.mark.parametrize("x", FAMILY)
def test_standard_formula_text_is_x_minus_x_plan(x):
    m = _FORMULA.match(derived(f"{x} B/(W) Plan"))
    assert m and (m["a"], m["b"]) == (x, f"{x} Plan")


@pytest.mark.data
@pytest.mark.parametrize("x", FAMILY)
def test_real_close_standard_is_x_minus_plan_and_operations_is_not(real_repo, x):
    e = engine(real_repo, x)
    assert e["std"] == pytest.approx(e["x"] - e["plan"], abs=0.005)  # the catalog formula, standard variant
    assert abs(e["ops"] - (e["x"] - e["plan"])) > 1.0  # Operations differs (K-005): the old text was false
