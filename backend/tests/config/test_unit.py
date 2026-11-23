"""Config store: validation, effective merge, history, revert, restore defaults, business validation.

SYNTHETIC: invented values; only the structure of config/*.yaml is real.

TRACE: REQ FR-09; ADR-0027
"""

from __future__ import annotations

import pytest

from app.agents.diagnostico.rules import load_rulebook, parse_rulebook
from app.config_store import catalog as K
from app.config_store import config_version, effective_params, preview_overrides
from app.config_store.service import ConfigError, ConfigService
from app.lenses.signals import load_signals

svc = ConfigService()


def alert(rule: str, field: str, value):
    return {"scope": "alert", "target": rule, "field": field, "value": value}


def messages(changes) -> list[str]:
    res, _ = svc.plan(changes)
    return [f"{i.field}: {i.message}" for i in res.errors]


# ---------------------------------------------------------------- defaults
def test_defaults_are_the_yaml_untouched():
    assert config_version() == 0
    assert load_rulebook() == parse_rulebook(K.default_alerts())
    assert effective_params() == {
        "gilc_max_abs": 1.0,
        "gilc_min_py": 50.0,
        "long_tail_k": 100.0,
        "concentration_min_accounts": 5.0,
        "rank_min_base": 50.0,
        "rank_min_base_eur": 50.0,
    }
    assert [c.value for s in load_signals().signals for c in s.all] == [
        c["value"] for s in K.default_signals()["signals"] for c in s.get("all", [])
    ]


# ---------------------------------------------------------------- validation (Spanish, field-specific)
def test_alerta_must_be_stricter_than_revisar_lt():
    (m,) = messages([alert("rev-vs-plan", "alerta", -0.03)])
    assert m.startswith("alerta: Alerta debe ser estrictamente más severa que Revisar")
    assert messages([alert("rev-vs-plan", "alerta", -0.05)])  # equal is not strictly more severe


def test_alerta_must_be_stricter_than_revisar_gt():
    assert messages([alert("missing-rev", "alerta", 50)])  # alerta 50 < revisar 100 on a gt rule
    assert not messages([alert("missing-rev", "alerta", 800)])


def test_cross_field_uses_the_combined_result():
    ok = [alert("rev-vs-plan", "revisar", -0.20), alert("rev-vs-plan", "alerta", -0.30)]
    assert not messages(ok)
    assert messages([alert("rev-vs-plan", "revisar", -0.20)])  # alerta stays -10 %: no longer stricter


def test_ranges():
    assert any("Fuera de rango" in m for m in messages([alert("rev-vs-plan", "revisar", 0.05)]))
    assert any("Fuera de rango" in m for m in messages([alert("rev-vs-plan", "revisar", -1.5)]))
    assert any("Fuera de rango" in m for m in messages([alert("cci-vs-plan", "revisar", -2.0)]))
    assert any("mayor o igual que 0" in m for m in messages([alert("missing-rev", "revisar", -1)]))
    assert any("min_abs" in m for m in messages([alert("rev-vs-plan", "min_abs", -1)]))
    assert any("número" in m for m in messages([alert("rev-vs-plan", "min_abs", "mucho")]))
    assert not messages([alert("rev-vs-plan", "min_abs", 0)])


def test_levels_subset_of_lenses_yaml():
    assert any(
        "Nivel no permitido: service_group" in m
        for m in messages([alert("rev-vs-plan", "levels", ["service_group"])])
    )
    assert any("al menos un nivel" in m for m in messages([alert("rev-vs-plan", "levels", [])]))
    assert not messages([alert("rev-vs-plan", "levels", ["summary", "cluster"])])
    res, _ = svc.plan([alert("rev-vs-plan", "levels", ["summary", "client"])])
    assert res.ok and "Cliente" in res.warnings[0].message


def test_enabling_a_rule_without_threshold_is_rejected():
    assert any("necesita un umbral" in m for m in messages([alert("cci-vs-lfy", "enabled", True)]))
    ok = [
        alert("cci-vs-lfy", "enabled", True),
        alert("cci-vs-lfy", "revisar", -0.03),
        alert("cci-vs-lfy", "alerta", -0.06),
    ]
    assert not messages(ok)


def test_unknown_fields_and_signals_and_params():
    assert messages([alert("nope", "revisar", -0.1)]) == ["revisar: Campo no editable"]
    assert messages([alert("rev-vs-plan", "name", "x")]) == ["name: Campo no editable"]
    assert any(
        "Fuera de rango" in m
        for m in messages([{"scope": "signal", "target": "concentration", "field": "c0", "value": 1.5}])
    )
    assert any(
        "Fuera de rango" in m
        for m in messages([{"scope": "param", "target": "long_tail_k", "field": "value", "value": 0}])
    )


def test_reason_is_mandatory():
    with pytest.raises(ConfigError) as e:
        svc.save([alert("rev-vs-plan", "min_abs", 400)], "corto", "ana")
    assert "motivo" in e.value.issues[0].message
    assert config_version() == 0


def test_no_op_change_is_rejected():
    assert messages([alert("rev-vs-plan", "min_abs", 500)]) == [
        "changes: Los valores propuestos ya son los vigentes"
    ]


# ---------------------------------------------------------------- effective merge
def test_override_applies_to_the_loader_and_renames_the_threshold_in_the_name():
    v = svc.save(
        [alert("rev-vs-plan", "revisar", -0.07), alert("rev-vs-plan", "alerta", -0.12)],
        "Umbral acordado con el CG Lead",
        "ana",
    )
    assert v == config_version() == 1
    r = next(x for x in load_rulebook().rules if x.id == "rev-vs-plan")
    assert r.threshold.lt == -0.07 and r.severity_bands.alerta == -0.12 and r.severity_bands.revisar == -0.07
    assert r.name == "Revenue B/(W) Plan < -7 % del plan"
    # the YAML default is untouched and another rule is not affected
    assert K.default_alerts()["rules"][0]["threshold"] == {"lt": -0.05}
    assert next(x for x in load_rulebook().rules if x.id == "sales-vs-plan").threshold.lt == -0.25


def test_signal_threshold_and_params_override():
    svc.save(
        [{"scope": "signal", "target": "concentration", "field": "c0", "value": 0.5}],
        "Concentración más estricta",
        "ana",
    )
    svc.save(
        [{"scope": "param", "target": "long_tail_k", "field": "value", "value": 150}],
        "Cola larga a 150 k$",
        "ana",
    )
    (c,) = next(s for s in load_signals().signals if s.id == "concentration").all
    assert c.value == 0.5
    assert effective_params()["long_tail_k"] == 150.0
    from app.api import nodes as N

    assert N.gilc_significance(1.0, 60.0) is True
    svc.save(
        [{"scope": "param", "target": "gilc_min_py", "field": "value", "value": 80}],
        "Base PY mínima 80 k€",
        "ana",
    )
    assert N.gilc_significance(1.0, 60.0) is False


def test_preview_overrides_never_touch_the_store_or_the_caches():
    with preview_overrides({("alert", "rev-vs-plan", "revisar"): -0.30}):
        assert next(r for r in load_rulebook().rules if r.id == "rev-vs-plan").threshold.lt == -0.30
    assert next(r for r in load_rulebook().rules if r.id == "rev-vs-plan").threshold.lt == -0.05
    assert config_version() == 0


# ---------------------------------------------------------------- history, revert, restore defaults
def _rev(rule="rev-vs-plan"):
    return next(r for r in load_rulebook().rules if r.id == rule)


def test_history_records_who_when_what_why():
    svc.save([alert("sales-vs-plan", "min_abs", 3000)], "Sales trimestral discontinuo", "ana")
    (h,) = svc.history("alert", "sales-vs-plan")
    assert (h["user"], h["field"], h["before"], h["after"], h["reason"], h["version"], h["kind"]) == (
        "ana", "min_abs", 2500.0, 3000.0, "Sales trimestral discontinuo", 1, "edit",
    )  # fmt: skip
    assert h["at"].startswith("20")


def test_revert_to_a_version_and_restore_defaults():
    svc.save([alert("rev-vs-plan", "min_abs", 300)], "Primera bajada del mínimo", "ana")  # v1
    svc.save(
        [alert("rev-vs-plan", "min_abs", 100), alert("rev-vs-plan", "levels", ["summary"])],
        "Segunda bajada y menos niveles",
        "bob",
    )  # v2
    assert _rev().min_abs == 100 and _rev().levels == ["summary"]
    v3 = svc.revert("alert", "rev-vs-plan", 1, "Volvemos a la primera versión", "carla")
    assert (_rev().min_abs, _rev().levels) == (300, K.default_alerts()["rules"][0]["levels"])
    assert {h["kind"] for h in svc.history("alert", "rev-vs-plan") if h["version"] == v3} == {"revert"}
    svc.reset("alert", "rev-vs-plan", "Restaurar los valores por defecto", "carla")
    assert _rev() == parse_rulebook(K.default_alerts()).rules[0]
    with pytest.raises(ConfigError):  # already at defaults
        svc.reset("alert", "rev-vs-plan", "Restaurar los valores por defecto", "carla")
    with pytest.raises(ConfigError):  # unknown version
        svc.revert("alert", "rev-vs-plan", 99, "Versión que no existe", "carla")


# ---------------------------------------------------------------- business status
def test_business_validation_flips_the_provisional_status_and_a_change_voids_it():
    assert _rev().status == "provisional"
    svc.mark_validated("rev-vs-plan", "Marta Ruiz (Controller)", "Validado en el comité de cierre", "ana")
    r = _rev()
    assert r.status == "active" and r.validated_by == "Marta Ruiz (Controller)" and r.validated_note
    assert load_rulebook().status == "provisional"  # other rules are still provisional
    svc.save([alert("rev-vs-plan", "min_abs", 400)], "Ajuste del mínimo tras el cierre", "ana")
    assert _rev().status == "provisional" and _rev().validated_by is None
    kinds = [h["kind"] for h in svc.history("alert", "rev-vs-plan")]
    assert kinds[:2] == ["invalidate", "edit"] or set(kinds[:2]) == {"invalidate", "edit"}


def test_validation_needs_name_note_and_a_live_rule():
    with pytest.raises(ConfigError) as e:
        svc.mark_validated("rev-vs-plan", "M", "corta", "ana")
    assert {i.field for i in e.value.issues} == {"by", "note"}
    with pytest.raises(ConfigError):
        svc.mark_validated("cci-vs-lfy", "Marta Ruiz", "Intento sobre una regla desactivada", "ana")


def test_whole_book_active_when_every_live_rule_is_validated():
    for r in svc.snapshot()["alerts"]:
        if r["enabled"]:
            svc.mark_validated(r["id"], "Marta Ruiz", "Validado por el comité de cierre", "ana")
    assert load_rulebook().status == "active"


def test_concentration_min_accounts_is_an_editable_integer_param_read_by_clusters():
    from app.lenses.clusters import min_accounts

    assert min_accounts() == 5  # default = the old signals.yaml constant (outputs unchanged)
    assert (
        next(s for s in K.default_signals()["signals"] if s["id"] == "concentration").get("min_accounts")
        is None
    )
    change = lambda v: [  # noqa: E731
        {"scope": "param", "target": "concentration_min_accounts", "field": "value", "value": v}
    ]
    assert messages(change(2.5)) == ["value: Debe ser un número entero de cuentas"]
    assert messages(change(0)) and messages(change(51))  # outside 1..50
    svc.save(change(8), "Concentración solo con 8 cuentas o más", "ana")
    assert min_accounts() == 8
