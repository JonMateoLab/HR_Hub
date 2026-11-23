"""ADR-0043: Consulta draws the answer in the shape the user asks for («en barras», «en tarta», «en tabla», «en línea»),
in the first question or as a follow-up, without re-planning and without changing a figure. The engine decides whether
the shape is honest: a tarta never for a signed gap or a ratio, a línea only over time; otherwise one sentence says why and
the answer is drawn as bars."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.pipeline import STATE_CONTEXT_KEY
from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
SUB_CG = {"kind": "dim", "name": "Sub-CG"}
BRIDGE = q1(s("puente", measures=[REV_PLAN_ABS], group_by=[SUB_CG]))
SPLIT = q1(s("composicion", measures=[REV], group_by=[SUB_CG]))
RANK = q1(s("ranking", measures=[REV], group_by=[SUB_CG]))
RATIO_RANK = q1(s("ranking", measures=[{"key": "CCI%"}], group_by=[SUB_CG]))


def charts(r):
    return [c for c in r.components if c["type"] == "chart"]


def tables(r):
    return [c for c in r.components if c["type"] == "table"]


def figures(r) -> dict[str, float]:
    """label -> value of every point / table cell drawn (what must not change across a format change)."""
    out: dict[str, float] = {}
    for c in r.components:
        for ser in c.get("series") or []:
            for p in ser["points"]:
                out[p["label"]] = p["value"]
        for row in c.get("rows") or []:
            for v in row["values"].values():
                out.setdefault(row["label"], v["value"])
    return out


def follow(eng, r, question, plan=None):
    return ask(eng, question, plan, state=r.meta["state_json"])


def test_a_bridge_asked_in_bars_is_bars_one_per_contribution(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿De dónde viene el gap de Revenue? En barras por Sub-CG", BRIDGE)
    assert r.meta["outcome"] in OK, r.answer_md
    (c,) = charts(r)
    assert c["kind"] == "bar", c
    labels = [p["label"] for p in c["series"][0]["points"]]
    assert "Plan" not in labels and "Real" not in labels, labels
    assert "Pequeñas cuentas (sin cliente)" in labels, labels
    assert any(p["value"] < 0 for p in c["series"][0]["points"])  # signed
    assert "Te lo pongo en barras." in r.answer_md, r.answer_md


def test_auto_bridge_is_still_a_waterfall(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿De dónde viene el gap de Revenue por Sub-CG?", BRIDGE)
    assert charts(r)[0]["kind"] == "waterfall"
    assert "Te lo pongo" not in r.answer_md


def test_a_follow_up_in_table_keeps_the_plan_and_every_figure(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "¿De dónde viene el gap de Revenue? En barras por Sub-CG", BRIDGE)
    r2 = follow(eng, r1, "Ahora en tabla")
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert r2.meta["path"] == "recognizer" and r2.meta["llm_calls"] == 0
    (t,) = tables(r2)
    assert not charts(r2)
    f1, f2 = figures(r1), figures(r2)
    assert all(f2[k] == v for k, v in f1.items()), (f1, f2)  # every bar is a row, same value
    assert {"Plan", "Real"} <= set(f2)  # the table also carries the bridge's ends
    assert "Te lo pongo en tabla." in r2.answer_md
    strip = lambda md: md.split("Te lo pongo")[0]  # noqa: E731
    assert strip(r1.answer_md) == strip(r2.answer_md)  # the text is the same answer


def test_a_pie_after_a_signed_gap_says_why_and_stays_in_bars(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "¿De dónde viene el gap de Revenue por Sub-CG?", BRIDGE)
    r2 = follow(eng, r1, "Ahora en tarta")
    assert r2.meta["outcome"] in OK, r2.answer_md
    (c,) = charts(r2)
    assert c["kind"] == "bar"
    assert "Una tarta no sirve para desviaciones con signo: lo dejo en barras." in r2.answer_md
    assert "Te lo pongo en tarta" not in r2.answer_md


def test_a_composition_of_an_amount_in_pie_shows_value_and_share(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Cómo se reparte el Revenue por Sub-CG? En tarta", SPLIT)
    assert r.meta["outcome"] in OK, r.answer_md
    (c,) = charts(r)
    assert c["kind"] == "pie", c
    pts = c["series"][0]["points"]
    assert all(p["value"] > 0 and 0 < p["share"] <= 100 for p in pts), pts
    assert abs(sum(p["share"] for p in pts) - 100) < 0.05, pts
    assert "Te lo pongo en tarta." in r.answer_md


def test_a_ratio_is_never_a_pie(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "CCI% por Sub-CG en tarta", RATIO_RANK)
    assert r.meta["outcome"] in OK, r.answer_md
    assert all(c["kind"] != "pie" for c in charts(r))
    assert "Una tarta no sirve para un ratio" in r.answer_md, r.answer_md


def test_a_table_asked_in_the_first_question_is_a_table(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Dame una tabla con el Revenue por Sub-CG", RANK)
    assert r.meta["outcome"] in OK, r.answer_md
    assert tables(r) and not charts(r), r.components


def test_a_line_without_a_time_axis_says_so_and_draws_bars(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "Revenue por Sub-CG", RANK)
    r2 = follow(eng, r1, "pásalo a línea")
    assert "Una línea necesita una serie en el tiempo; lo dejo en barras." in r2.answer_md, r2.answer_md
    assert charts(r2)[0]["kind"] == "bar"
    assert figures(r1) == figures(r2)


def test_the_shape_is_kept_by_the_next_follow_up(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "¿Cómo se reparte el Revenue por Sub-CG? En tarta", SPLIT)
    assert r1.meta["state_json"]["presentation"] == "pie"
    r2 = follow(eng, r1, "¿y en Sales?")
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert charts(r2)[0]["kind"] == "pie", r2.components
    assert "Sigo en tarta." in r2.answer_md


def test_a_kept_shape_that_cannot_be_drawn_says_so_without_promising_bars(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "¿Cómo se reparte el Revenue por Sub-CG? En tarta", SPLIT)
    r2 = follow(eng, r1, "¿y por Service Group?")  # one group in the synthetic close: no pie, no bars
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert not charts(r2)
    assert "lo dejo como está" in r2.answer_md and "barras" not in r2.answer_md, r2.answer_md


def test_a_new_question_from_scratch_goes_back_to_auto(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "¿Cómo se reparte el Revenue por Sub-CG? En tarta", SPLIT)
    r2 = follow(eng, r1, "¿De dónde viene la desviación de Revenue frente al plan por Sub-CG?", BRIDGE)
    assert charts(r2)[0]["kind"] == "waterfall"


@pytest.mark.parametrize(
    "text", ["Ahora en tarta", "ahora en tarta?", "Mejor en tabla", "ponlo en tabla", "¿Y en barras?"]
)
def test_format_follow_ups_never_call_the_translator(tools, text):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "¿Cómo se reparte el Revenue por Sub-CG?", SPLIT)
    r2 = ask(
        eng, text, None, state=r1.meta["state_json"]
    )  # no recorded plan: a translator call would raise ReplayMiss
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert STATE_CONTEXT_KEY


def test_a_replayed_plan_keeps_its_pie(tools):
    from app.agents.consulta.v4.state.model import ConversationState

    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Cómo se reparte el Revenue por Sub-CG? En tarta", SPLIT)
    plan = ConversationState.from_json(r.meta["state_json"]).focus.query
    again = eng.replay(plan, presentation="pie")
    assert charts(again)[0]["kind"] == "pie"
    assert figures(again) == figures(r)
    assert charts(eng.replay(plan))[0]["kind"] == "stacked_bar"
