"""/api/config: admin-only access, dry-run preview counts, save, revert, cache invalidation. SYNTHETIC data.

TRACE: REQ FR-09; ADR-0027
"""

from __future__ import annotations

import base64
import json

from app.api.identity import NOT_ADMIN, principal_groups

CH = {"scope": "alert", "target": "rev-vs-plan", "field": "min_abs", "value": 100}
SAVE = {"changes": [CH], "reason": "Bajamos el mínimo para ver más desvíos"}
WRITES = [
    ("post", "/api/config/preview", {"changes": [CH]}),
    ("post", "/api/config/save", SAVE),
    ("post", "/api/config/alerts/rev-vs-plan/validate", {"by": "Marta Ruiz", "note": "Validado en comité"}),
    ("post", "/api/config/revert", {"scope": "alert", "target": "rev-vs-plan", "version": None, "reason": "Volver al valor base"}),
    ("get", "/api/config", None),
    ("get", "/api/config/history", None),
]  # fmt: skip


def _call(c, method, url, body):
    return c.get(url) if method == "get" else c.post(url, json=body)


def test_role_in_me(synthetic_client, admin):
    assert synthetic_client.get("/api/me").json()["role"] == "admin"


def test_viewer_gets_403_on_every_config_endpoint_and_nothing_changes(synthetic_client, viewer):
    assert synthetic_client.get("/api/me").json()["role"] == "viewer"
    for method, url, body in WRITES:
        r = _call(synthetic_client, method, url, body)
        assert r.status_code == 403 and r.json()["detail"] == NOT_ADMIN, url
    assert synthetic_client.get("/api/alerts/rules").status_code == 200  # the read-only rulebook stays open


def test_isolated_test_user_is_a_viewer(synthetic_client, monkeypatch):
    monkeypatch.delenv("SPP_ADMINS", raising=False)
    monkeypatch.setenv("SPP_USER", "spp-e2e")
    assert synthetic_client.get("/api/me").json()["role"] == "viewer"


def test_admin_list_comes_from_users_yaml_when_env_is_unset(synthetic_client, monkeypatch):
    monkeypatch.setenv("SPP_USER", "K.Telleria.Kennedy")
    assert synthetic_client.get("/api/me").json()["role"] == "admin"


def test_entra_group_claim_grants_admin(synthetic_client, monkeypatch):
    monkeypatch.setenv("SPP_AUTH_MODE", "easy-auth")
    monkeypatch.setenv("SPP_ADMIN_GROUP", "g-admins")
    principal = base64.b64encode(
        json.dumps({"claims": [{"typ": "groups", "val": "g-admins"}]}).encode()
    ).decode()
    h = {"X-MS-CLIENT-PRINCIPAL-NAME": "bob@acme.com", "X-MS-CLIENT-PRINCIPAL": principal}
    assert synthetic_client.get("/api/me", headers=h).json()["role"] == "admin"
    assert (
        synthetic_client.get("/api/me", headers={"X-MS-CLIENT-PRINCIPAL-NAME": "bob@acme.com"}).json()["role"]
        == "viewer"
    )
    assert principal_groups("not-base64!") == set()


def test_get_config_shows_defaults_and_business_units(synthetic_client, admin):
    cfg = synthetic_client.get("/api/config").json()
    assert cfg["version"] == 0 and cfg["target_alerts_per_lens"] == {"min": 3, "max": 10}
    rule = next(r for r in cfg["alerts"] if r["id"] == "rev-vs-plan")
    assert (rule["revisar"], rule["alerta"], rule["min_abs"], rule["unit"], rule["direction"]) == (
        -0.05,
        -0.10,
        500.0,
        "ratio",
        "lt",
    )
    assert rule["status"] == "provisional" and rule["overridden"] == []
    assert {p["id"] for p in cfg["params"]} == {
        "gilc_max_abs",
        "gilc_min_py",
        "long_tail_k",
        "concentration_min_accounts",
        "rank_min_base",
        "rank_min_base_eur",
    }
    assert "service_group" not in [lv["id"] for lv in cfg["levels"]]


def _per_lens(c, lenses) -> dict[str, set[str]]:
    return {
        ln: {a["id"] for a in c.get("/api/alerts", params={"lens": ln}).json()["alerts"]} for ln in lenses
    }


def test_preview_counts_and_appearing_alerts_then_save_applies(synthetic_client, admin):
    c = synthetic_client
    pv = c.post("/api/config/preview", json={"changes": [CH]}).json()
    assert pv["valid"] and pv["lenses"]
    ids = [ln["lens"] for ln in pv["lenses"]]
    before = _per_lens(c, ids)
    assert all(ln["now"] == len(before[ln["lens"]]) for ln in pv["lenses"])
    appear = {ln["lens"]: {a["id"] for a in ln["appear"]} for ln in pv["lenses"]}
    assert any(appear.values())
    assert all(
        ln["proposed"] - ln["now"] == ln["appear_total"] - ln["disappear_total"] for ln in pv["lenses"]
    )
    assert (
        _per_lens(c, ids) == before and c.get("/api/config").json()["version"] == 0
    )  # a dry run writes nothing

    saved = c.post("/api/config/save", json=SAVE)
    assert saved.status_code == 200 and saved.json()["version"] == 1
    after = _per_lens(c, ids)  # lens cache dropped: the new threshold applies at once
    assert {ln: after[ln] - before[ln] for ln in ids} == appear
    assert all(len(after[ln["lens"]]) == ln["proposed"] for ln in pv["lenses"])


def test_save_rejects_invalid_and_reasonless_changes_with_spanish_field_errors(synthetic_client, admin):
    bad = {"changes": [{**CH, "field": "alerta", "value": -0.03}], "reason": "Prueba de validación"}
    r = synthetic_client.post("/api/config/save", json=bad)
    assert r.status_code == 422
    (e,) = r.json()["detail"]["errors"]
    assert (e["target"], e["field"]) == ("rev-vs-plan", "alerta") and "más severa" in e["message"]
    r = synthetic_client.post("/api/config/save", json={**SAVE, "reason": "corto"})
    assert r.status_code == 422 and r.json()["detail"]["errors"][0]["field"] == "reason"
    assert synthetic_client.get("/api/config").json()["version"] == 0


def test_preview_of_an_invalid_change_returns_errors_not_counts(synthetic_client, admin):
    r = synthetic_client.post("/api/config/preview", json={"changes": [{**CH, "value": -5}]}).json()
    assert r["valid"] is False and r["errors"][0]["field"] == "min_abs" and r["lenses"] == []


def test_signal_change_previews_as_not_touching_alerts(synthetic_client, admin):
    ch = {"scope": "signal", "target": "concentration", "field": "c0", "value": 0.5}
    r = synthetic_client.post("/api/config/preview", json={"changes": [ch]}).json()
    assert r["valid"] and r["lenses"] == [] and "no modifica las alertas" in r["note"]


def test_validate_history_and_revert_flow(synthetic_client, admin):
    c = synthetic_client
    c.post("/api/config/save", json=SAVE)
    v = c.post(
        "/api/config/alerts/rev-vs-plan/validate", json={"by": "Marta Ruiz", "note": "Validado en comité"}
    )
    assert v.status_code == 200
    rule = next(r for r in v.json()["config"]["alerts"] if r["id"] == "rev-vs-plan")
    assert rule["status"] == "active" and rule["validation"]["by"] == "Marta Ruiz"
    rules = c.get("/api/alerts/rules").json()["rules"]
    assert (
        next(r for r in rules if r["id"] == "rev-vs-plan")["status"] == "active"
    )  # badge source, no code change in views
    hist = c.get("/api/config/history", params={"scope": "alert", "target": "rev-vs-plan"}).json()["history"]
    assert {h["kind"] for h in hist} == {"edit", "validate"} and all(h["user"] == admin for h in hist)
    back = c.post(
        "/api/config/revert",
        json={"scope": "alert", "target": "rev-vs-plan", "version": 1, "reason": "Volver a la versión 1"},
    )
    assert back.status_code == 200
    rule = next(r for r in back.json()["config"]["alerts"] if r["id"] == "rev-vs-plan")
    assert rule["min_abs"] == 100 and rule["validation"] is None
    reset = c.post(
        "/api/config/revert",
        json={
            "scope": "alert",
            "target": "rev-vs-plan",
            "version": None,
            "reason": "Restaurar valores por defecto",
        },
    )
    assert next(r for r in reset.json()["config"]["alerts"] if r["id"] == "rev-vs-plan")["overridden"] == []
