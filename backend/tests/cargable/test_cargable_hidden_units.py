"""Hidden units (config/cargable/hidden_units.yaml): Commercial and Strategy & Consulting are never shown; Commercial, which
must have no people, raises an alert if it has any. Synthetic pivot (no confidential data)."""

from __future__ import annotations

import dataclasses

import pytest

from app.cargable import ask, quality, views


def write_cfg(tmp_path, monkeypatch, hidden, no_people):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text(
        "hidden_units:\n" + "".join(f"  - {u}\n" for u in hidden) + "no_people_units:\n" + "".join(f"  - {u}\n" for u in no_people),
        encoding="utf-8",
    )
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)


@pytest.fixture()
def hide_a(tmp_path, monkeypatch):
    """The synthetic pivot has one service, ``A``: hidden AND must have no people."""
    write_cfg(tmp_path, monkeypatch, ["A"], ["A"])


@pytest.fixture()
def hide_a_only(tmp_path, monkeypatch):
    """``A`` is hidden but is allowed to have people (like Strategy & Consulting)."""
    write_cfg(tmp_path, monkeypatch, ["A"], [])


def as_unit(load, name, fte=None):
    """The same cut with its only service renamed (and optionally with a different FTE on every leaf)."""
    fact = load.fact.assign(l3=name)
    if fte is not None:
        fact = fact.assign(fte=fte)
    return dataclasses.replace(load, fact=fact)


def test_default_config():
    assert views.hidden_units() == frozenset({"Commercial", "Strategy & Consulting"})
    assert views.no_people_units() == frozenset({"Commercial"})  # Strategy & Consulting is hidden, but may have people


def test_a_missing_config_hides_nothing(tmp_path):
    p = tmp_path / "nope.yaml"
    assert views.hidden_units(p) == frozenset() and views.no_people_units(p) == frozenset()


def test_is_hidden_path_looks_at_the_unit_only(syn):
    assert views.is_hidden_path("Commercial") and views.is_hidden_path("Commercial > Products > X")
    assert not views.is_hidden_path("Digital Core > Commercial") and not views.is_hidden_path("Song")


# ---------- omitted from lists, kept in the totals
def test_the_unit_is_left_out_of_every_list(syn, hide_a):
    assert views.by_service(syn, "PTD")["rows"] == []
    assert views.tree(syn, "PTD")["children"] == []
    assert views.bridge(syn, "PTD")["rows"] == []
    assert views.evolution([syn], "PTD")["services"] == {}
    assert views.service_by_level(syn, "PTD")["rows"] == []


def test_it_is_listed_when_nothing_is_hidden(syn, tmp_path, monkeypatch):
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", tmp_path / "none.yaml")
    assert [r["label"] for r in views.by_service(syn, "PTD")["rows"]] == ["A"]


def test_totals_still_include_the_hidden_unit_so_they_reconcile(syn, hide_a):
    s = views.summary(syn, "PTD")["total"]
    assert s["fte"] == pytest.approx(19) and s["chg"] == pytest.approx(1550 / 1900)
    assert views.by_service(syn, "PTD")["total"]["fte"] == pytest.approx(19)


def test_levels_and_dimensions_are_not_affected(syn, hide_a):
    assert views.by_level(syn, "PTD")["rows"] and views.by_dimension(syn, "PTD", "country")["rows"]


# ---------- the ingest report never names a hidden unit
def _dq(checks):
    return {"summary": {"fail": 0, "warn": 2, "ok": 1}, "checks": checks}


def test_ingest_checks_lose_hidden_units_and_the_summary_is_recounted(hide_a_only):
    checks = [
        {"id": "only-hidden", "status": "warn", "detail": "unidades: ['A']", "units": ["A"]},
        {"id": "mixed", "status": "warn", "detail": "unidades L3: ['A', 'B']", "units": ["A", "B"]},
        {"id": "fine", "status": "ok", "detail": "todo bien"},
    ]
    out = views._dq_without_hidden_units(_dq(checks))
    ids = [c["id"] for c in out["checks"]]
    assert ids == ["mixed", "fine"]  # a check that only flagged hidden units disappears
    mixed = out["checks"][0]
    assert mixed["units"] == ["B"] and mixed["detail"] == "unidades L3: ['B']" and "A" not in mixed["detail"]
    assert out["summary"] == {"fail": 0, "warn": 1, "ok": 1}


def test_a_report_with_nothing_hidden_is_returned_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", tmp_path / "none.yaml")
    dq = _dq([{"id": "x", "status": "warn", "detail": "d", "units": ["A"]}])
    assert views._dq_without_hidden_units(dq) is dq


def test_quality_endpoint_data_and_summary_agree(syn, hide_a_only):
    q = views.quality(syn)["dq"]
    assert q["summary"] == {s: sum(1 for c in q["checks"] if c["status"] == s) for s in ("fail", "warn", "ok")}
    assert views.summary(syn, "PTD")["dq"] == q["summary"]


# ---------- quality evidence
def test_evidence_rows_under_a_hidden_unit_are_dropped(hide_a_only):
    ev = {"units": ["A", "B"], "top_nodes": [{"path": "A > X", "fte": 1}, {"path": "B > Y", "fte": 2}], "worst": [{"node": "A", "d": 1}]}
    out = quality._drop_hidden(ev)
    assert out == {"units": ["B"], "top_nodes": [{"path": "B > Y", "fte": 2}], "worst": []}


def test_no_quality_finding_names_a_hidden_unit_except_the_people_alert(syn, hide_a_only):
    findings = quality.evaluate_quality(syn)["alerts"]
    text = str([{k: v for k, v in f.items() if k not in ("id",)} for f in findings])
    assert "'A'" not in text and "A >" not in text  # the only service of the pivot is hidden: it is named nowhere


# ---------- people in a unit that must have none is an alert
def finding(load):
    return [f for f in quality.evaluate_quality(load)["alerts"] if f["rule"] == "unit-with-people"]


def test_people_in_the_unit_raise_an_alarm_that_exposes_no_data(syn, hide_a):
    (f,) = finding(syn)
    assert f["severity"] == "ALERTA" and f["key"] == "A" and f["period"] == "PTD"
    assert "no debería tener ninguna" in f["message"]
    # an alarm, not a report: no FTE, no hours, no nodes anywhere in the finding (the pivot has 19 FTE in this unit)
    assert f["value"] == 1.0 and f["unit"] == "aviso" and f["evidence"] == {"unit": "A"}
    assert not any(ch.isdigit() for ch in f["message"]) and "19" not in str(f)


def test_a_hidden_unit_that_may_have_people_never_alerts(syn, hide_a_only):
    assert finding(syn) == []


def test_no_people_no_alert(syn, hide_a):
    assert finding(dataclasses.replace(syn, fact=syn.fact.assign(fte=0.0))) == []


def test_a_tiny_fte_is_still_an_alert(syn, hide_a):
    f = finding(dataclasses.replace(syn, fact=syn.fact.assign(fte=0.0).assign(fte=lambda d: d["fte"].where(d.index != 0, 0.01))))
    assert [x["severity"] for x in f] == ["ALERTA"]


# ---------- Consulta: no figures about a hidden unit
@pytest.mark.parametrize("name", ["Commercial", "Strategy & Consulting"])
def test_consulta_shows_no_figures_for_a_hidden_unit(syn, syn_repo, name):
    a = ask.answer(f"¿Cómo va {name}?", as_unit(syn, name), "PTD", syn_repo)
    assert a["components"] == [] and not a["verified"] and a["outcome"] == "clarify"
    assert f"No se muestran datos de **{name}**" in a["answer_md"]
    assert not any(ch.isdigit() for ch in a["answer_md"])


def test_consulta_points_to_the_alert_only_when_a_no_people_unit_has_people(syn, syn_repo):
    with_people = ask.answer("¿Y Commercial?", as_unit(syn, "Commercial"), "PTD", syn_repo)
    assert "alerta de calidad activa" in with_people["answer_md"]
    nobody = ask.answer("¿Y Commercial?", as_unit(syn, "Commercial", fte=0.0), "PTD", syn_repo)
    assert "alerta" not in nobody["answer_md"].lower()
    sc = ask.answer("¿Y Strategy & Consulting?", as_unit(syn, "Strategy & Consulting"), "PTD", syn_repo)
    assert "alerta" not in sc["answer_md"].lower()  # it may have people: no alert, so nothing to point at


def test_the_services_answer_never_lists_it(syn, syn_repo, hide_a):
    a = ask.answer("¿Qué servicios van peor frente al objetivo?", syn, "PTD", syn_repo)
    assert all(r["label"] != "A" for c in a["components"] for r in c.get("rows", []))
