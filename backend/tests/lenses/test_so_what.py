"""Every figure of a lens' "so what" sentence is the engine's figure, and the sentence prints no other number (R1).

Synthetic Book1 (unit) and the real Sep FY27 load (-m data).

TRACE: REQ FR-06; ADR-0026; UX audit R1
"""

from __future__ import annotations

import re

import pytest

from app.api import schemas as S

LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]
NUM = re.compile(r"[+−-]?\d[\d.,]*(?: ?(?:k\$|%|pp))?")


def _vs(x):
    """Every V object ({value, unit, display}) nested in the sections' data."""
    if isinstance(x, dict):
        if set(x) == {"value", "unit", "display"}:
            yield x
        for y in x.values():
            yield from _vs(y)
    elif isinstance(x, list):
        for y in x:
            yield from _vs(y)


def _is_small_share(f, head):
    sp = head.data["kpis"][0].get("split")
    return (
        bool(sp)
        and f["unit"] == "%"
        and f["value"] == pytest.approx(100 * sp["small_accounts"]["value"] / sp["total"]["value"], abs=0.01)
    )


def _check(page):
    head = next(s for s in page.sections if s.id == "headline")
    sw = head.data["so_what"]
    assert sw and sw["text"].endswith(".")
    engine = [x for s in page.sections if s.id != "headline" for x in _vs(s.data)]
    engine += [x for k in head.data["kpis"] for x in _vs(k)]
    text = sw["text"]
    for f in sw["figures"]:
        assert f["display"] in text
        if f["unit"] == "count":
            continue
        if _is_small_share(f, head):  # the one derived figure: small accounts / total gap (checked below)
            continue
        bare = f["display"].lstrip("+")
        assert any(
            e["unit"] == f["unit"] and e["value"] == f["value"] and e["display"].lstrip("+") == bare
            for e in engine
        ), f"figure not in the engine's sections: {f}"
    # no number in the text beyond the figures (labels may contain digits; money/percent/pp tokens may not)
    rest = text
    for f in sorted(sw["figures"], key=lambda f: -len(f["display"])):
        rest = rest.replace(f["display"], "§")
    assert not re.search(r"\d[\d.,]*\s?(k\$|%|pp)", rest), rest
    return sw, head


@pytest.mark.parametrize("lens", LENSES)
def test_so_what_figures_are_engine_figures_synthetic(synthetic_client, lens):
    r = synthetic_client.get(f"/api/lenses/{lens}")
    assert r.status_code == 200, r.text
    _check(S.LensPage.model_validate(r.json()))


@pytest.mark.data
@pytest.mark.parametrize("lens", LENSES)
def test_so_what_figures_are_engine_figures_real(real_client, lens):
    page = S.LensPage.model_validate(real_client.get(f"/api/lenses/{lens}").json())
    sw, head = _check(page)
    if lens == "cg-lead":
        k = head.data["kpis"][0]
        assert sw["text"].startswith("Revenue −5.372,28 k$ frente a plan: −5.072,19 k$ (94,41 %)")
        assert "el rendimiento de cuentas asignadas es −300,09 k$" in sw["text"]
        assert "LS como mayor desviación (−1.166,70 k$)" in sw["text"]
        share = next(f for f in sw["figures"] if f["unit"] == "ratio" or f["display"].endswith("%"))
        assert share["value"] == pytest.approx(
            100 * k["split"]["small_accounts"]["value"] / k["split"]["total"]["value"], abs=0.01
        )
    if lens == "top-clients":
        acc = next(s for s in page.sections if s.id == "accounts").data
        n = sum(1 for r in acc["rows"] if r["signals"])
        assert f"{n} de {acc['rows_total']} cuentas con señales" in sw["text"]
    if lens == "mid-market":
        comp = next(s for s in page.sections if s.id == "compliance").data
        everything = comp["rows"] + (comp.get("anomalies") or [])
        under = [r for r in everything if (r["gap"]["value"] or 0) < 0]
        worst = min(under, key=lambda r: r["gap"]["value"])
        # a plan anomaly is still a cluster: counted, and named when it is the largest gap
        assert f"{len(under)} de {len(everything)} clusters por debajo de plan" in sw["text"]
        assert f"el mayor desvío es {worst['label']}" in sw["text"]
