"""Mi panel: una tarjeta es una definición, se recalcula al pintarla, y dice SOBRE QUÉ CORTE está hecha.

Lo que estos tests protegen:
* ninguna cifra se guarda nunca (ADR-0042): si se guardara, una tarjeta enseñaría cifras viejas con aspecto de nuevas;
* ``pinned`` y ``latest`` son cosas distintas y la tarjeta lo dice; mirando el mismo guardado sobre dos cortes salen
  dos cifras, y ese es justo el engaño que hay que evitar;
* una tarjeta que no se puede recalcular vuelve SIN cifras y con el motivo, nunca con un número de otro perímetro;
* las tarjetas de otro no se ven ni se tocan.
"""

from __future__ import annotations

import json

import pytest

from app.cargable import panel
from app.cargable.ingest import build_load
from app.cargable.panel_store import CardNotFound, CargablePanelStore, PanelError
from app.cargable.repo import CargableRepository
from tests.cargable.synthetic_detalle import DATE, make_raw

OWNER = "jon"
OTHER = "otra_persona"


@pytest.fixture()
def store(tmp_path) -> CargablePanelStore:
    return CargablePanelStore(tmp_path / "panel.sqlite")


@pytest.fixture()
def two_cuts(tmp_path) -> CargableRepository:
    """Dos cortes con cifras distintas: lo mínimo para que 'congelado' y 'vivo' puedan diferir."""
    repo = CargableRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw(date=DATE.replace(month=10, day=31), chg_scale=0.9), "b" * 64, "syn_261031.xlsx"))
    repo.save_load(build_load(make_raw(), "a" * 64, "syn_261115.xlsx"))
    return repo


def _unit(repo: CargableRepository) -> str:
    from app.cargable import views

    return views.by_service(repo.get(), "PTD")["rows"][0]["label"]


def _add(repo, store, **kw):
    base = {"kind": "focus", "raw_definition": {"by": "level"}, "period": "PTD", "cut_mode": "pinned",
            "as_of": None, "title": None}
    return panel.add_card(repo, store, OWNER, **{**base, **kw})


# ------------------------------------------------------------------ una definición, nunca una cifra
def test_a_card_stores_a_definition_and_no_figure(two_cuts, store) -> None:
    card = _add(two_cuts, store, raw_definition={"path": _unit(two_cuts), "by": "level"})["card"]
    blob = json.dumps(store.get(OWNER, card["id"]).definition)
    assert "chg" not in blob and "fte" not in blob and "deficit" not in blob
    assert set(store.get(OWNER, card["id"]).definition) == {*panel.FOCUS_KEYS, "by"}


def test_rendering_recomputes_from_the_engine(two_cuts, store) -> None:
    from app.cargable import focus as focus_mod

    card = _add(two_cuts, store, raw_definition={"by": "level"}, cut_mode="latest")["card"]
    res = panel.render(two_cuts, store.get(OWNER, card["id"]))
    direct = focus_mod.focus(two_cuts.get(), "PTD", None, "level")
    assert res["payload"]["node"]["chg"] == pytest.approx(direct["node"]["chg"])
    assert res["payload"]["node"]["deficit_hrs"] == pytest.approx(direct["node"]["deficit_hrs"])


# ------------------------------------------------------------------ la quincena frente a la pregunta viva
def test_pinned_and_latest_are_different_things(two_cuts, store) -> None:
    cuts = [c["as_of"] for c in two_cuts.cuts()]
    old, new = cuts[0], cuts[-1]
    definition = {"by": "level"}
    pinned = _add(two_cuts, store, raw_definition=definition, cut_mode="pinned", as_of=old)["card"]
    latest = _add(two_cuts, store, raw_definition=definition, cut_mode="latest", as_of=old)["card"]

    rp = panel.render(two_cuts, store.get(OWNER, pinned["id"]))
    rl = panel.render(two_cuts, store.get(OWNER, latest["id"]))

    assert rp["as_of_used"] == old and rp["moved"] is False
    assert rl["as_of_used"] == new and rl["moved"] is True  # se recalcula Y lo dice
    assert rp["payload"]["node"]["chg"] != rl["payload"]["node"]["chg"]  # el engaño que esto evita


def test_a_pinned_card_never_moves(two_cuts, store) -> None:
    old = two_cuts.cuts()[0]["as_of"]
    card = _add(two_cuts, store, cut_mode="pinned", as_of=old)["card"]
    for _ in range(3):
        assert panel.render(two_cuts, store.get(OWNER, card["id"]))["as_of_used"] == old


def test_a_latest_card_on_its_own_cut_is_not_flagged_as_moved(two_cuts, store) -> None:
    new = two_cuts.cuts()[-1]["as_of"]
    card = _add(two_cuts, store, cut_mode="latest", as_of=new)["card"]
    assert panel.render(two_cuts, store.get(OWNER, card["id"]))["moved"] is False


def test_the_cut_mode_can_be_changed_without_losing_the_card(two_cuts, store) -> None:
    old = two_cuts.cuts()[0]["as_of"]
    card = _add(two_cuts, store, cut_mode="pinned", as_of=old)["card"]
    store.update(OWNER, card["id"], cut_mode="latest")
    res = panel.render(two_cuts, store.get(OWNER, card["id"]))
    assert res["as_of_used"] == two_cuts.cuts()[-1]["as_of"]
    assert res["saved_as_of"] == old  # no se olvida de cuándo se guardó


def test_the_same_view_pinned_and_live_are_two_cards(two_cuts, store) -> None:
    d = {"by": "level"}
    a = _add(two_cuts, store, raw_definition=d, cut_mode="pinned")["card"]
    b = _add(two_cuts, store, raw_definition=d, cut_mode="latest")["card"]
    assert a["id"] != b["id"]


# ------------------------------------------------------------------ no duplicar, no desbordar
def test_saving_the_same_thing_twice_does_not_duplicate(two_cuts, store) -> None:
    first = _add(two_cuts, store, raw_definition={"by": "level"})
    again = _add(two_cuts, store, raw_definition={"by": "level"}, title="otro título")
    assert first["created"] is True and again["created"] is False
    assert first["card"]["id"] == again["card"]["id"]
    assert len(store.list(OWNER)) == 1


def test_the_card_limit_is_enforced(two_cuts, store, monkeypatch) -> None:
    monkeypatch.setattr("app.cargable.panel_store.MAX_CARDS", 2)
    _add(two_cuts, store, raw_definition={"by": "level"})
    _add(two_cuts, store, raw_definition={"by": "country"})
    with pytest.raises(PanelError) as e:
        _add(two_cuts, store, raw_definition={"by": "industry"})
    assert e.value.status == 409


def test_an_invalid_definition_is_refused(two_cuts, store) -> None:
    with pytest.raises(PanelError):
        _add(two_cuts, store, raw_definition={"by": "cliente"})
    with pytest.raises(PanelError):
        _add(two_cuts, store, kind="consulta", raw_definition={"question": "   "})
    with pytest.raises(PanelError):
        _add(two_cuts, store, cut_mode="cuando_sea")


# ------------------------------------------------------------------ lo que no se puede recalcular
def test_an_impossible_card_comes_back_without_figures(two_cuts, store) -> None:
    card = _add(two_cuts, store, raw_definition={"path": "Unidad Que No Existe", "by": "org"}, cut_mode="latest")["card"]
    res = panel.render(two_cuts, store.get(OWNER, card["id"]))
    assert res["stale"] is True
    assert res["payload"] is None  # jamás una cifra de otro perímetro
    assert res["reason"]


def test_a_pinned_card_whose_cut_is_gone_says_so(two_cuts, store, tmp_path) -> None:
    old = two_cuts.cuts()[0]["as_of"]
    card = _add(two_cuts, store, cut_mode="pinned", as_of=old)["card"]
    empty = CargableRepository(tmp_path / "vacio")
    res = panel.render(empty, store.get(OWNER, card["id"]))
    assert res["stale"] is True and res["payload"] is None
    assert old in res["reason"]


# ------------------------------------------------------------------ el dueño
def test_cards_of_another_owner_are_invisible(two_cuts, store) -> None:
    card = _add(two_cuts, store)["card"]
    assert store.list(OTHER) == []
    with pytest.raises(CardNotFound):
        store.get(OTHER, card["id"])
    with pytest.raises(CardNotFound):
        store.delete(OTHER, card["id"])
    with pytest.raises(CardNotFound):
        store.update(OTHER, card["id"], title="mío ahora")
    assert store.get(OWNER, card["id"]).title == card["title"]


def test_owner_falls_back_to_a_local_namespace(monkeypatch) -> None:
    monkeypatch.delenv("CARGABLE_USER", raising=False)
    assert panel.owner_of(None) == panel.DEFAULT_OWNER
    assert panel.owner_of("  ") == panel.DEFAULT_OWNER
    assert panel.owner_of("ana") == "ana"
    monkeypatch.setenv("CARGABLE_USER", "equipo")
    assert panel.owner_of(None) == "equipo"


# ------------------------------------------------------------------ orden y borrado
def test_deleting_keeps_the_positions_tidy(two_cuts, store) -> None:
    ids = [_add(two_cuts, store, raw_definition={"by": b})["card"]["id"] for b in ("level", "country", "industry")]
    store.delete(OWNER, ids[0])
    assert [c.position for c in store.list(OWNER)] == [0, 1]


def test_reordering_moves_one_card(two_cuts, store) -> None:
    ids = [_add(two_cuts, store, raw_definition={"by": b})["card"]["id"] for b in ("level", "country", "industry")]
    store.update(OWNER, ids[2], order=0)
    assert [c.id for c in store.list(OWNER)][0] == ids[2]


# ------------------------------------------------------------------ tarjeta de consulta
def test_a_consulta_card_replays_the_question(two_cuts, store) -> None:
    unit = _unit(two_cuts)
    card = _add(
        two_cuts, store, kind="consulta", cut_mode="latest",
        raw_definition={"question": "¿dónde tengo los problemas?", "scope": {"path": unit}},
    )["card"]
    assert card["title"] == "¿dónde tengo los problemas?"  # el título por defecto es la pregunta
    res = panel.render(two_cuts, store.get(OWNER, card["id"]))
    assert res["stale"] is False
    assert res["payload"]["answer_md"]
    assert unit in res["payload"]["understood"]


@pytest.mark.data
def test_real_cut_card_matches_the_live_view(real_cuts_repo, store) -> None:
    from app.cargable import focus as focus_mod

    definition = {"path": "Digital Core > AI and Data", "level": "Senior Manager", "by": "country"}
    card = panel.add_card(real_cuts_repo, store, OWNER, kind="focus", raw_definition=definition, period="PTD",
                          cut_mode="latest", as_of=None, title=None)["card"]
    res = panel.render(real_cuts_repo, store.get(OWNER, card["id"]))
    live = focus_mod.focus(real_cuts_repo.get(), "PTD", definition["path"], "country", {"level": "Senior Manager"})
    assert res["payload"]["node"]["chg"] == pytest.approx(live["node"]["chg"])
    assert res["payload"]["node"]["deficit_hrs"] == pytest.approx(live["node"]["deficit_hrs"])
    assert res["stale"] is False
