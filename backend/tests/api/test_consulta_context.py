"""WP-E + UX S0/S5: conversation fields in every consulta log, `context_used`, and the `reset` / `drop` directives.
TRACE: design 20 WP-E, §4; CONVERSATION-UX-REVIEW S0, S3, S5."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.agent import AskResult
from app.agents.consulta.session import turn_log_context
from app.agents.consulta.v2.pipeline import StepLog
from app.agents.consulta.v4 import pipeline
from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, PFilter, Query, Step
from app.agents.consulta.v4.state.model import ConversationState
from app.consulta import context_used as CU
from app.consulta import runner


def _q(vals=("PORTUGAL",), measure="Revenue", gb=()):
    return Query(steps=(Step(
        id="s1", output="ranking", measures=(MeasureSpec(key=measure),),
        perimeter=PFilter(dim="Sub-CG", values=vals), group_by=tuple(Axis(kind="dim", name=g) for g in gb),
    ),))  # fmt: skip


def _state(q, prev=None):
    base = ConversationState.from_json(prev) if prev else ConversationState.new("L1")
    return base.after_data(q).to_json()


PORTUGAL = "perimeter:Sub-CG=PORTUGAL"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")
    monkeypatch.setenv("SPP_ADMINS", "alice")
    monkeypatch.setenv("SPP_CONSULTA_TRACE_REDACT", "0")
    monkeypatch.setattr(runner, "LOG_PATH", tmp_path / "consulta.jsonl")


# ------------------------------------------------------------------------------------------------ logging (WP-E)
def test_v2_step_rows_carry_conversation_turn_and_previous_question(tmp_path):
    log = StepLog("q1", tmp_path / "c.jsonl")
    with turn_log_context("conv-1", 3, "¿cómo va Revenue?", keep_text=False):
        log.step("plan", {"a": 1}, {"b": 2}, 5)
    row = json.loads((tmp_path / "c.jsonl").read_text())
    assert (row["conversation_id"], row["turn_seq"]) == ("conv-1", 3)
    assert len(row["prev_question_hash"]) == 16 and "prev_question" not in row  # redacted: hash only
    log.step("after", {}, {}, 1)  # outside a turn: no stale fields
    assert "conversation_id" not in json.loads((tmp_path / "c.jsonl").read_text().splitlines()[1])


def test_prev_question_text_only_when_not_redacted(tmp_path):
    log = StepLog("q1", tmp_path / "c.jsonl")
    with turn_log_context("c", 2, "pregunta previa", keep_text=True):
        log.step("plan", {}, {}, 1)
    assert json.loads((tmp_path / "c.jsonl").read_text())["prev_question"] == "pregunta previa"


def _v3_stub(monkeypatch):
    res = AskResult(
        answer_md="ok",
        verified=True,
        meta={"outcome": "verified", "trace_id": "tr-9", "state_json": {"focus": None}},
    )
    monkeypatch.setattr(pipeline, "answer_v3", lambda q, c, h: res)


def test_turn_link_rows_carry_conversation_fields(synthetic_client, monkeypatch, tmp_path):
    _v3_stub(monkeypatch)
    cid = synthetic_client.post("/api/ask", json={"question": "primera"}).json()["conversation_id"]
    assert (
        synthetic_client.post("/api/ask", json={"question": "segunda", "conversation_id": cid}).status_code
        == 200
    )
    links = [json.loads(x) for x in (tmp_path / runner.TURNS_LOG_NAME).read_text().splitlines()]
    assert [(link["turn_seq"], link["conversation_id"]) for link in links] == [(1, cid), (2, cid)]
    assert links[1]["prev_question"] == "primera" and links[1]["trace_id"] == "tr-9"
    assert links[1]["engine"] == "v4:v3" and "prev_question_hash" not in links[0]


def test_turn_link_hides_text_when_redacted(synthetic_client, monkeypatch, tmp_path):
    monkeypatch.setenv("SPP_CONSULTA_TRACE_REDACT", "1")
    _v3_stub(monkeypatch)
    cid = synthetic_client.post("/api/ask", json={"question": "primera"}).json()["conversation_id"]
    synthetic_client.post("/api/ask", json={"question": "segunda", "conversation_id": cid})
    row = json.loads((tmp_path / runner.TURNS_LOG_NAME).read_text().splitlines()[1])
    assert row["prev_question_hash"] and "prev_question" not in row and "question" not in row


# ------------------------------------------------------------------------------------------------ v3 context_used
def test_v3_patch_inherits_perimeter_and_reports_the_measure_change():
    prev = _state(_q())
    new = _state(_q(measure="Sales"), prev)
    cu = CU.v3_context_used(prev, new, {"plan": {"type": "patch"}}, "¿y en sales?")
    assert [i["key"] for i in cu["inherited"]] == [PORTUGAL]
    assert cu["changed"][0]["label"] == "Sales" and cu["changed"][0]["was"] == "Revenue"
    assert cu["dropped"] == [] and cu["fresh"] is False and cu["from_turn"] == 1
    assert cu["inherited"][0]["droppable"] is True


def test_v3_format_only_follow_up_shows_no_inherited_context_banner():
    """ADR-0043: «Ahora en tabla» is a no-op patch (same output, same figures): nothing was inherited that could be wrong."""
    prev = _state(_q(gb=("Sub-CG",)))
    new = _state(_q(gb=("Sub-CG",)), prev)
    fmt = {"plan": {"type": "patch", "ops": [{"op": "set_output", "output": "ranking"}]}}
    assert CU.v3_context_used(prev, new, fmt, "Ahora en tabla") is None
    # an explicit user drop / reset is still reported, and a real output change still shows what it carried
    assert CU.v3_context_used(prev, new, fmt, "Ahora en tabla", note="x")["note"] == "x"
    real = {"plan": {"type": "patch", "ops": [{"op": "set_output", "output": "composicion"}]}}
    assert CU.v3_context_used(prev, new, real, "como reparto")["inherited"]


def test_v3_new_query_drops_the_old_perimeter_and_says_so_unless_the_question_names_it():
    prev = _state(_q())
    new = _state(_q(("ESPAÑA",)), prev)
    cu = CU.v3_context_used(prev, new, {"plan": {"type": "query"}}, "revenue en España")
    assert (
        cu["fresh"] is True
        and [i["label"] for i in cu["dropped"]] == ["Sub-CG = PORTUGAL"]
        and cu["inherited"] == []
    )
    same = CU.v3_context_used(prev, _state(_q(), prev), {"plan": {"type": "query"}}, "revenue en Portugal")
    assert same["inherited"] == [] and same["dropped"] == []  # named by the user: not «inherited»


def test_v3_no_context_on_first_turn_or_when_focus_did_not_move():
    assert CU.v3_context_used(None, _state(_q()), {"plan": {"type": "query"}}, "q") is None
    prev = _state(_q())
    stale = ConversationState.from_json(prev).after_refusal().to_json()
    assert CU.v3_context_used(prev, stale, None, "q") is None
    assert (
        CU.v3_context_used({"focus": "LS"}, {"focus": "LS"}, None, "q") is None
    )  # corrupt payloads never raise


def test_v3_values_are_labels_never_figures():
    q = Query(steps=(Step(id="s1", output="ranking", measures=(MeasureSpec(key="Revenue"),),
        condition={"op": "cmp", "measure": {"key": "Revenue"}, "cmp": ">", "threshold": {"value": 123456.0, "unit": "k$"}}),))  # fmt: skip
    labels = [i["label"] for i in CU.v3_items(q)]
    assert "Condición sobre Revenue" in labels and not any("123" in x for x in labels)


def test_v3_drop_removes_one_filter_and_reset_keeps_the_load():
    prev = _state(_q(gb=("Master Client Level 1 Name",)))
    state, items = CU.v3_apply_drop(prev, [PORTUGAL, "perimeter:nope", "measure:Revenue"])
    assert [i["key"] for i in items] == [PORTUGAL]  # unknown and non-removable keys are ignored
    left = [i["key"] for i in CU.v3_items(ConversationState.from_json(state).focus.query)]
    assert PORTUGAL not in left and "measure:Revenue" in left
    fresh = ConversationState.from_json(CU.v3_reset_state(prev))
    assert fresh.focus is None and fresh.load_id == "L1" and fresh.turn_seq == 1


# ------------------------------------------------------------------------------------------------ v2 context_used
V2_PREV = {
    "intent": "ranking_desviacion",
    "metrics": ["Revenue"],
    "perimeter": {"filters": {"Sub-CG": "PORTUGAL"}},
    "group_by": ["Master Client Level 1 Name"],
}


def test_v2_follow_up_inherits_the_perimeter_and_shows_the_metric_change():
    new = {**V2_PREV, "metrics": ["Sales"], "follow_up_of": "x"}
    cu = CU.v2_context_used(V2_PREV, new, "¿y en sales?")
    assert [i["key"] for i in cu["inherited"]] == [PORTUGAL, "group_by:Master Client Level 1 Name"]
    assert cu["changed"][0]["was"] == "Revenue"


def test_v2_new_question_reports_dropped_context_and_first_turn_is_none():
    new = {"intent": "valor", "metrics": ["Revenue"], "perimeter": {}}
    cu = CU.v2_context_used(V2_PREV, new, "revenue total")
    assert cu["fresh"] is True and {i["key"] for i in cu["dropped"]} == {
        PORTUGAL,
        "group_by:Master Client Level 1 Name",
    }
    assert CU.v2_context_used(None, new, "q") is None


def test_v2_drop_edits_the_previous_plan():
    plan, items = CU.v2_apply_drop(V2_PREV, [PORTUGAL])
    assert plan["perimeter"]["filters"] == {} and [i["key"] for i in items] == [PORTUGAL]
    assert V2_PREV["perimeter"]["filters"] == {"Sub-CG": "PORTUGAL"}  # the stored plan is not mutated


def test_parse_directives_is_strict():
    assert CU.parse_directives({"reset": "1", "drop": [PORTUGAL, 5, "x" * 500]}) == (True, [PORTUGAL])
    assert CU.parse_directives({"reset": "0", "drop": "nope"}) == (False, [])
    assert CU.parse_directives(None) == (False, [])


# ------------------------------------------------------------------------------------------------ HTTP
def _v3_fake(seen):
    def fake(q, ctx, hist):
        seen.append((ctx.get(pipeline.STATE_CONTEXT_KEY), list(hist or [])))
        st = ConversationState.from_json(ctx.get(pipeline.STATE_CONTEXT_KEY)) or ConversationState.new("L1")
        patch = "y" in q.split()[0].lower()
        base = st.focus.query if st.focus else _q()
        new = st.after_data(_q(measure="Sales") if patch else base)
        return AskResult(answer_md="v3", verified=True, meta={
            "plan_json": {"plan": {"type": "patch" if patch else "query"}}, "state_json": new.to_json(),
            "outcome": "verified", "trace_id": "tr", "understood": "u", "assumptions": []})  # fmt: skip

    return fake


def test_http_v3_follow_up_persists_context_used_and_reload_returns_it(synthetic_client, monkeypatch):
    seen: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _v3_fake(seen))
    a = synthetic_client.post("/api/ask", json={"question": "revenue portugal"}).json()
    assert "context_used" not in a  # first turn: nothing inherited
    b = synthetic_client.post(
        "/api/ask", json={"question": "y sales", "conversation_id": a["conversation_id"]}
    ).json()
    assert [i["key"] for i in b["context_used"]["inherited"]] == [PORTUGAL]
    turns = synthetic_client.get(f"/api/conversations/{a['conversation_id']}").json()["turns"]
    assert (
        turns[1]["context_used"] == b["context_used"]
        and "context_used" not in turns[0]
        or turns[0]["context_used"] is None
    )


def test_http_v3_drop_removes_the_filter_before_the_engine_and_says_so(synthetic_client, monkeypatch):
    seen: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _v3_fake(seen))
    a = synthetic_client.post("/api/ask", json={"question": "revenue"}).json()
    cid = a["conversation_id"]
    b = synthetic_client.post(
        "/api/ask",
        json={"question": "y sales", "conversation_id": cid, "context": {"drop": [PORTUGAL]}},
    ).json()
    state = ConversationState.from_json(seen[-1][0])
    assert PORTUGAL not in [i["key"] for i in CU.v3_items(state.focus.query)]
    assert [i["label"] for i in b["context_used"]["dropped"]] == ["Sub-CG = PORTUGAL"]
    assert "drop" not in json.dumps(
        synthetic_client.get(f"/api/conversations/{cid}").json()["context"]
    )  # per-turn only


def test_http_v3_reset_gives_a_fresh_state_and_the_note(synthetic_client, monkeypatch):
    seen: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _v3_fake(seen))
    cid = synthetic_client.post("/api/ask", json={"question": "revenue"}).json()["conversation_id"]
    b = synthetic_client.post(
        "/api/ask",
        json={"question": "y sales", "conversation_id": cid, "context": {"reset": "1"}},
    ).json()
    assert ConversationState.from_json(seen[-1][0]).focus is None
    assert b["context_used"]["fresh"] is True and b["context_used"]["note"] == CU.NOTE_RESET
    assert [i["key"] for i in b["context_used"]["dropped"]] == [PORTUGAL]


# ------------------------------------------------------------------------------------------------ redo: replace the latest turn
def _list_engine(seen):
    """A v3 stand-in whose «suma?» is NOT idempotent: it answers over whatever list the state it receives describes."""

    def fake(q, ctx, hist):
        st = ConversationState.from_json(ctx.get(pipeline.STATE_CONTEXT_KEY)) or ConversationState.new("L1")
        keys = [i["key"] for i in CU.v3_items(st.focus.query)] if st.focus else []
        seen.append((st.turn_seq, keys))
        patch = q.startswith("suma")
        base = st.focus.query if st.focus else _q()
        new = st.after_data(base)
        return AskResult(answer_md=f"base turn {st.turn_seq}; lista {keys}", verified=True, meta={
            "plan_json": {"plan": {"type": "patch" if patch else "query"}}, "state_json": new.to_json(),
            "outcome": "verified", "trace_id": "tr", "assumptions": []})  # fmt: skip

    return fake


def test_http_v3_quitar_replaces_the_latest_turn_and_reruns_from_the_state_before_it(
    synthetic_client, monkeypatch
):
    seen: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _list_engine(seen))
    cid = synthetic_client.post("/api/ask", json={"question": "lista portugal"}).json()["conversation_id"]
    synthetic_client.post("/api/ask", json={"question": "suma?", "conversation_id": cid})
    b = synthetic_client.post(
        "/api/ask",
        json={
            "question": "suma?",
            "conversation_id": cid,
            "context": {"drop": [PORTUGAL], "redo": "1"},
        },
    ).json()
    assert seen[-1] == (
        1,
        [k for k in seen[-1][1] if k != PORTUGAL],
    )  # state of turn 1 (not turn 2), without the filter
    assert PORTUGAL not in seen[-1][1] and "base turn 1" in b["answer_md"]
    assert [i["label"] for i in b["context_used"]["dropped"]] == ["Sub-CG = PORTUGAL"]
    turns = synthetic_client.get(f"/api/conversations/{cid}").json()["turns"]
    assert [t["question"] for t in turns] == ["lista portugal", "suma?"] and turns[1]["id"] == b[
        "turn_id"
    ]  # one live answer
    assert [i["label"] for i in turns[1]["context_used"]["dropped"]] == [
        "Sub-CG = PORTUGAL"
    ]  # same line on reload
    nxt = synthetic_client.post("/api/ask", json={"question": "otra", "conversation_id": cid}).json()
    assert seen[-1][0] == 2 and nxt["answer_md"].startswith(
        "base turn 2"
    )  # the superseded turn's state is gone


def test_http_v3_reset_with_redo_starts_from_nothing_and_a_failed_rerun_keeps_the_old_answer(
    synthetic_client, monkeypatch
):
    seen: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _list_engine(seen))
    cid = synthetic_client.post("/api/ask", json={"question": "lista portugal"}).json()["conversation_id"]
    synthetic_client.post("/api/ask", json={"question": "suma?", "conversation_id": cid})

    def boom(q, ctx, hist):
        raise pipeline.LlmUnavailable("x") if hasattr(pipeline, "LlmUnavailable") else RuntimeError("x")

    monkeypatch.setattr(pipeline, "answer_v3", boom)
    r = synthetic_client.post(
        "/api/ask",
        json={
            "question": "suma?",
            "conversation_id": cid,
            "context": {"reset": "1", "redo": "1"},
        },
    )
    assert r.status_code == 503
    assert (
        len(synthetic_client.get(f"/api/conversations/{cid}").json()["turns"]) == 3
    )  # nothing was superseded (the 503 turn is the 3rd)
    monkeypatch.setattr(pipeline, "answer_v3", _list_engine(seen))
    b = synthetic_client.post(
        "/api/ask",
        json={
            "question": "suma?",
            "conversation_id": cid,
            "context": {"reset": "1", "redo": "1"},
        },
    ).json()
    assert seen[-1][1] == [] and b["context_used"]["note"] == CU.NOTE_RESET


def test_redo_alone_or_without_directive_is_ignored(synthetic_client, monkeypatch):
    seen: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _list_engine(seen))
    cid = synthetic_client.post("/api/ask", json={"question": "lista portugal"}).json()["conversation_id"]
    synthetic_client.post(
        "/api/ask",
        json={"question": "suma?", "conversation_id": cid, "context": {"redo": "1"}},
    )
    assert len(synthetic_client.get(f"/api/conversations/{cid}").json()["turns"]) == 2
