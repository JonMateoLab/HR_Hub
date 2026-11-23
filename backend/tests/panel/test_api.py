"""/api/panel (SYNTHETIC close): pin, list, rename/reorder, delete, render, per-user isolation, no LLM."""

from __future__ import annotations

import pytest

from tests.panel.support import answer


@pytest.fixture(autouse=True)
def _user(monkeypatch):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")
    monkeypatch.setenv("SPP_ADMINS", "alice")


def _turn(client, engine, user: str = "alice", **fill):
    """A stored, verified turn with the components and state of a real engine answer (recorded plan, no model)."""
    res = answer(engine)
    st = client.app.state.spp.conversations
    conv = st.create(user, "revenue por cliente", None, {})
    t = st.append_turn(conv.id, user, "revenue por cliente")
    args = dict(
        answer_md=res.answer_md, charts=res.charts, tool_calls=res.tool_calls, verified=res.verified,
        components=res.components, engine="v3", plan=res.meta["plan_json"], state=res.meta["state_json"],
        outcome=res.meta["outcome"],
    )  # fmt: skip
    args.update(fill)
    st.fill_turn(t.id, user, **args)
    return conv.id, t.id


def _pin(client, engine, **kw):
    cid, tid = _turn(client, engine)
    return (
        client.post("/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid, **kw}),
        cid,
        tid,
    )


def test_pin_list_render_a_consulta_card(synthetic_client, engine, spy):
    r, cid, tid = _pin(synthetic_client, engine)
    assert r.status_code == 201, r.text
    card = r.json()["card"]
    assert r.json()["created"] and card["kind"] == "consulta" and card["owner"] == "alice"
    assert card["title"] == "revenue por cliente" and card["source"]["turn_id"] == tid
    assert (
        card["definition"]["plan"]["steps"] and "components" not in card["definition"]
    )  # a definition, not figures
    assert [c["id"] for c in synthetic_client.get("/api/panel").json()] == [card["id"]]
    rr = synthetic_client.get(f"/api/panel/{card['id']}/render")
    assert rr.status_code == 200, rr.text
    d = rr.json()
    assert d["status"] == "ok" and d["components"] and d["period"] and d["how"]["tool_calls"]
    assert d["source_line"] == "De tu pregunta: «revenue por cliente»"
    assert spy.calls == []


def test_pinning_the_same_answer_twice_is_idempotent(synthetic_client, engine):
    r1, cid, tid = _pin(synthetic_client, engine)
    r2 = synthetic_client.post(
        "/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid}
    )
    assert (
        r2.status_code == 200
        and not r2.json()["created"]
        and r2.json()["card"]["id"] == r1.json()["card"]["id"]
    )


def test_pin_a_lens_section_with_filters_and_render_it(synthetic_client, engine):
    body = {"kind": "lens", "lens": "cg-lead", "lens_filters": {"sub_cg": "LS"}}
    r = synthetic_client.post("/api/panel", json=body)
    assert r.status_code == 201, r.text
    card = r.json()["card"]
    assert card["definition"]["lens_filters"] == {"sub_cg": "LS"} and card["definition"]["section_id"]
    d = synthetic_client.get(f"/api/panel/{card['id']}/render").json()
    assert d["status"] == "ok" and d["lens"]["section"]["id"] == card["definition"]["section_id"]
    assert d["source_line"] == "Lente CG Lead · Sub-CG = LS"


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "lens", "lens": "no-existe"},
        {"kind": "lens", "lens": "cg-lead", "lens_filters": {"sub_cg": "NO-EXISTE"}},
        {"kind": "lens", "lens": "cg-lead", "lens_filters": {"cluster": "x"}},  # not a cg-lead filter
        {"kind": "lens", "lens": "cg-lead", "filters": {"zzz": "1"}},
        {"kind": "lens", "lens": "cg-lead", "section_id": "nope"},
        {"kind": "lens", "lens": "cg-lead", "extra": 1},  # strict schema
        {"kind": "otra"},
    ],
)
def test_bad_pins_are_refused(synthetic_client, engine, body):
    assert synthetic_client.post("/api/panel", json=body).status_code in (404, 422)
    assert synthetic_client.get("/api/panel").json() == []


def test_pin_refuses_what_cannot_be_recomputed(synthetic_client, engine):
    cid, tid = _turn(synthetic_client, engine, outcome="failed", verified=False)
    r = synthetic_client.post("/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid})
    assert r.status_code == 422 and "verificadas" in r.json()["detail"]
    cid, tid = _turn(synthetic_client, engine, components=[], charts=[])
    r = synthetic_client.post("/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid})
    assert r.status_code == 422 and "gráfico ni tabla" in r.json()["detail"]
    cid, tid = _turn(synthetic_client, engine, state=None)
    assert (
        synthetic_client.post(
            "/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid}
        ).status_code
        == 422
    )


def test_pin_with_a_plan_that_no_longer_validates_is_refused(synthetic_client, engine, monkeypatch):
    cid, tid = _turn(synthetic_client, engine)
    from app.agents.consulta.v4.qpl import QVError

    monkeypatch.setattr(engine, "check_plan", lambda p: [QVError("QV-99", "", "ya no vale")])
    r = synthetic_client.post("/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid})
    assert r.status_code == 422 and "ya no vale" in r.json()["detail"]


def test_rename_and_reorder(synthetic_client, engine):
    ids = [
        synthetic_client.post(
            "/api/panel", json={"kind": "lens", "lens": "cg-lead", "section_id": s, "title": f"c{i}"}
        ).json()["card"]["id"]
        for i, s in enumerate(["headline", "bridge", "heatmap"])
    ]
    r = synthetic_client.patch(f"/api/panel/{ids[2]}", json={"title": "  Nuevo  ", "order": 0})
    assert r.status_code == 200 and r.json()["title"] == "Nuevo" and r.json()["position"] == 0
    assert [c["title"] for c in synthetic_client.get("/api/panel").json()] == ["Nuevo", "c0", "c1"]
    assert synthetic_client.patch(f"/api/panel/{ids[0]}", json={}).status_code == 422
    assert synthetic_client.patch(f"/api/panel/{ids[0]}", json={"title": "   "}).status_code == 422
    assert synthetic_client.patch(f"/api/panel/{ids[0]}", json={"order": -1}).status_code == 422
    assert synthetic_client.patch(f"/api/panel/{ids[0]}", json={"nombre": "x"}).status_code == 422


def test_delete_then_404(synthetic_client, engine):
    cid = synthetic_client.post("/api/panel", json={"kind": "lens", "lens": "cg-lead"}).json()["card"]["id"]
    assert synthetic_client.delete(f"/api/panel/{cid}").status_code == 204
    assert synthetic_client.delete(f"/api/panel/{cid}").status_code == 404
    assert synthetic_client.get(f"/api/panel/{cid}/render").status_code == 404


def test_users_never_see_or_touch_each_others_panels(synthetic_client, engine, monkeypatch):
    mine = synthetic_client.post("/api/panel", json={"kind": "lens", "lens": "cg-lead"}).json()["card"]["id"]
    monkeypatch.setenv("SPP_USER", "bob")
    assert synthetic_client.get("/api/panel").json() == []
    assert synthetic_client.get(f"/api/panel/{mine}/render").status_code == 404
    assert synthetic_client.patch(f"/api/panel/{mine}", json={"title": "x"}).status_code == 404
    assert synthetic_client.delete(f"/api/panel/{mine}").status_code == 404
    cid, tid = _turn(synthetic_client, engine, user="alice")  # alice's conversation: bob cannot pin from it
    r = synthetic_client.post("/api/panel", json={"kind": "consulta", "conversation_id": cid, "turn_id": tid})
    assert r.status_code == 404
    monkeypatch.setenv("SPP_USER", "alice")
    assert [c["id"] for c in synthetic_client.get("/api/panel").json()] == [mine]


def test_a_stale_card_renders_200_with_the_honest_message_and_no_figures(
    synthetic_client, engine, monkeypatch
):
    r, *_ = _pin(synthetic_client, engine)
    cid = r.json()["card"]["id"]
    from app.agents.consulta.v4.qpl import QVError

    monkeypatch.setattr(engine, "check_plan", lambda p: [QVError("QV-99", "", "la medida X ya no existe")])
    d = synthetic_client.get(f"/api/panel/{cid}/render").json()
    assert (
        d["status"] == "stale"
        and d["error"] == "Esta tarjeta ya no se puede recalcular: la medida X ya no existe"
    )
    assert d["components"] == [] and d["lens"] is None and d["how"] is None


def test_the_51st_card_is_a_409(synthetic_client, engine):
    store = synthetic_client.app.state.spp.panel
    for i in range(50):
        store.add("alice", "lens", f"c{i}", {}, {"lens": "cg-lead", "n": i}, dedupe_key=f"k{i}")
    r = synthetic_client.post("/api/panel", json={"kind": "lens", "lens": "cg-lead"})
    assert r.status_code == 409 and "50" in r.json()["detail"]


def test_ask_and_conversation_expose_what_the_portal_needs_to_pin(synthetic_client, engine):
    cid, tid = _turn(synthetic_client, engine)
    turn = synthetic_client.get(f"/api/conversations/{cid}").json()["turns"][0]
    assert turn["pin_formats"] == ["chart"]
    cid2, tid2 = _turn(synthetic_client, engine, outcome="failed", verified=False)
    assert synthetic_client.get(f"/api/conversations/{cid2}").json()["turns"][0]["pin_formats"] is None


def test_width_defaults_to_full_and_patches(synthetic_client, engine):
    card = synthetic_client.post("/api/panel", json={"kind": "lens", "lens": "cg-lead"}).json()["card"]
    assert card["width"] == "full"
    r = synthetic_client.patch(f"/api/panel/{card['id']}", json={"width": "half"})
    assert r.status_code == 200 and r.json()["width"] == "half"
    assert synthetic_client.get("/api/panel").json()[0]["width"] == "half"
    r = synthetic_client.patch(f"/api/panel/{card['id']}", json={"width": "half", "title": "Otro", "order": 0})
    assert r.status_code == 200 and r.json()["title"] == "Otro"
    assert synthetic_client.patch(f"/api/panel/{card['id']}", json={"width": "third"}).status_code == 422


def test_a_pinned_pie_replays_as_a_pie(synthetic_client, engine, spy):
    """ADR-0043: the shape the user asked for is part of the card's definition and is applied on every recompute."""
    from tests.consulta.v4.e2e_support import REV, q1, s

    split = q1(s("composicion", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    res = answer(engine, "¿Cómo se reparte el Revenue por Sub-CG? En tarta", split)
    assert [c.get("kind") for c in res.components if c["type"] == "chart"] == ["pie"], res.components
    st = synthetic_client.app.state.spp.conversations
    conv = st.create("alice", "reparto", None, {})
    t = st.append_turn(conv.id, "alice", "¿Cómo se reparte el Revenue por Sub-CG? En tarta")
    st.fill_turn(
        t.id, "alice", answer_md=res.answer_md, charts=res.charts, tool_calls=res.tool_calls, verified=res.verified,
        components=res.components, engine="v3", plan=res.meta["plan_json"], state=res.meta["state_json"],
        outcome=res.meta["outcome"],
    )  # fmt: skip
    r = synthetic_client.post("/api/panel", json={"kind": "consulta", "conversation_id": conv.id, "turn_id": t.id})
    assert r.status_code == 201, r.text
    card = r.json()["card"]
    assert card["definition"]["presentation"]["view"] == "pie"
    d = synthetic_client.get(f"/api/panel/{card['id']}/render").json()
    assert d["status"] == "ok", d
    (chart,) = [c for c in d["components"] if c["type"] == "chart"]
    assert chart["kind"] == "pie" and all("share" in p for p in chart["series"][0]["points"])
    pinned = {p["label"]: p["value"] for p in chart["series"][0]["points"]}
    asked = {p["label"]: p["value"] for c in res.components if c["type"] == "chart" for p in c["series"][0]["points"]}
    assert pinned == asked
    assert spy.calls == []
