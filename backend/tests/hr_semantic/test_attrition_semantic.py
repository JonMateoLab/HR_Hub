"""The Attrition semantic layer against the engine and the source reader. Attrition was built on the layer: nothing is described twice."""

from __future__ import annotations

import re

from app.attrition import ask, engine, source
from app.hr_semantic import load

CAT = load("attrition")


def _row_keys(eng) -> set[str]:
    v = eng.attrition_view()["kpi"]
    flat = {
        k for k, x in v.items() if not isinstance(x, (dict, bool))
    }  # a window is described by its two figures, not as a whole
    for k, x in v.items():
        if isinstance(x, dict):
            flat |= {f"{k}.{kk}" for kk in x}
    return flat


def test_every_engine_field_of_a_metric_exists(at_eng):
    keys = _row_keys(at_eng)
    for m in CAT.metrics.values():
        if "engine" in m:
            assert m["engine"] in keys, f"{m['id']}: the engine has no {m['engine']!r}"


def test_every_figure_the_engine_returns_is_described(at_eng):
    described = {m["engine"] for m in CAT.metrics.values() if "engine" in m}
    returned = _row_keys(at_eng)
    assert returned <= described, sorted(returned - described)


def test_rates_use_the_denominator_the_layer_says():
    for kind in engine.KINDS:
        for w, _months in engine.WINDOWS:
            m = CAT.metrics[f"{kind}_rate_{w}"]
            assert (m["numerator"], m["denominator"]) == (f"{kind}_sep_{w}", f"avg_hc_{w}") and not m[
                "additive"
            ]
    assert CAT.metrics["total_sep_12m"]["kind"] == "derived" and CAT.metrics["voluntary_sep_12m"]["additive"]
    assert (
        not CAT.metrics["hc_end"]["additive"] and not CAT.metrics["hc_begin"]["additive"]
    )  # a stock is never added


def test_dimensions_levels_windows_and_hierarchy_are_the_engines():
    doc = CAT.dimensions_doc
    assert tuple(doc["levels"]) == engine.LEVELS and tuple(doc["kinds"]) == engine.KINDS
    assert doc["windows"] == {w: m for w, m in engine.WINDOWS} and doc["hierarchy"] == list(source.ORG)
    keys = dict(zip(("country", *source.ORG, "level"), source.KEYS, strict=True))
    for d in CAT.dimensions.values():
        assert d["source"] == keys[d["column"]], d["id"]
    assert set(keys) == {d["column"] for d in CAT.dimensions.values()}  # no key of the sheet goes undescribed


def test_the_vocabulary_names_only_what_exists():
    v = CAT.vocabulary
    assert set(v["windows"]) == {w for w, _ in engine.WINDOWS}
    assert all(re.compile(p) for p in v["windows"].values())


def test_ask_reads_the_layer():
    assert set(ask.P) == set(CAT.vocabulary["patterns"]) and ask.STOP == set(CAT.vocabulary["stop_caps"])
    assert [w for w, _ in ask.WINDOW_PATS] == list(CAT.vocabulary["windows"])


def test_a_hidden_unit_is_not_named_in_the_layer():
    from app.cargable import views

    text = " ".join(str(v) for v in (CAT.metrics, CAT.dimensions, CAT.vocabulary, CAT.rules)).lower()
    for unit in views.hidden_units():
        assert unit.lower() not in text
