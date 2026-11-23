"""Signals: deterministic YAML rules (a new signal = YAML only), labelled 'señal, no predicción', provisional.

SYNTHETIC metrics. TRACE: REQ FR-09; ADR-0026
"""

from __future__ import annotations

import pytest

from app.lenses import common as K
from app.lenses import signals as SG


def metrics(**kw):
    base = {m: None for m in SG.METRIC_UNITS}
    base.update(kw)
    return base


def ids(subject, **kw):
    return [h.id for h in SG.evaluate(subject, metrics(**kw))]


def test_the_five_v1_rules():
    assert ids("account", cci_bw_plan_pp=-0.021) == ["margin-down"]
    assert ids("account", cci_bw_plan_pp=-0.019) == []
    assert ids("account", b2b=0.4, backlog_months=5.0) == ["weak-book"]
    assert ids("account", b2b=0.4, backlog_months=7.0) == []  # needs BOTH
    assert ids("account", missing_rev=100.1) == ["unbilled"] and ids("account", missing_rev=100.0) == []
    assert ids("block", missing_rev=150.0) == ["unbilled"]
    assert ids("account", rev_gilc=-0.01) == ["no-growth"] and ids("account", rev_gilc=None) == []
    assert ids("cluster", top3_share=0.61) == ["concentration"]
    assert ids("account", top3_share=0.9) == []  # concentration applies to clusters only


def test_hits_are_labelled_and_deterministic():
    a = SG.evaluate("account", metrics(cci_bw_plan_pp=-0.05, missing_rev=500.0, cci_pct=0.2))
    b = SG.evaluate("account", metrics(cci_bw_plan_pp=-0.05, missing_rev=500.0, cci_pct=0.2))
    assert a == b and [h.id for h in a] == ["margin-down", "unbilled"]
    assert all(h.disclaimer == "señal, no predicción" and h.status == "provisional" for h in a)
    assert "−5,00 pp" in a[0].detail and "500,00 k$" in a[1].detail


def test_a_new_signal_is_yaml_only(tmp_path):
    y = tmp_path / "signals.yaml"
    y.write_text(
        """
version: 1
status: provisional
disclaimer: "señal, no predicción"
months_basis: "aprox."
signals:
  - id: tiny-revenue
    label: "Ingreso mínimo"
    applies_to: [account]
    severity: REVISAR
    all: [{metric: revenue, op: "<", value: 10}]
    detail: "Revenue {revenue} (umbral {t0})"
""",
        encoding="utf-8",
    )
    book = SG.load_signals(y)
    hits = SG.evaluate("account", metrics(revenue=3.0), book)
    assert [h.id for h in hits] == ["tiny-revenue"] and "3,00 k$" in hits[0].detail
    assert SG.evaluate("account", metrics(revenue=30.0), book) == []


def test_unknown_metric_or_operator_is_rejected(tmp_path):
    y = tmp_path / "s.yaml"
    y.write_text(
        'version: 1\nstatus: p\ndisclaimer: d\nmonths_basis: m\nsignals:\n  - {id: x, label: x, applies_to: [account], all: [{metric: nope, op: "<", value: 1}], detail: d}\n'
    )
    with pytest.raises(ValueError):
        SG.load_signals(y)


def test_labels_follow_the_business_words():
    assert K.lab(None) == "Sin valor" and K.lab("") == "Sin valor"
    assert K.lab("0") == "Pequeñas cuentas (sin cliente)"
    assert K.lab("0", zero_is_small=False) == "0"
    assert K.lab("AIRBUS") == "AIRBUS"
