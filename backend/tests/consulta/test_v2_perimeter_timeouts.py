"""Review 2026-10-27: industry words = Sub-CG (A2), deterministic perimeter footer + subtitles (A2), planner timeout
retry + friendly message (A5), client drill for ranking / puente (analyzer).

TRACE: REQ FR-11 (TDS §7); review A2, A5; ADR-0025
"""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from app.agents.consulta.v2 import llm as L
from app.agents.consulta.v2.perimeter import (
    complex_question_message,
    normalize_industry_filters,
    perimeter_text,
)
from app.analysis.contracts import Plan
from tests.consulta.test_v2_pipeline import FakeCli, ask, data, plan_json  # noqa: F401


@pytest.mark.parametrize(
    ("filters", "question", "expected"),
    [
        ({"Industry": "LS"}, "¿Cuánto Revenue tiene Life Sciences?", {"Sub-CG": "LS"}),
        ({"Industry Segment": "Life Sciences"}, "Revenue de Life Sciences", {"Sub-CG": "LS"}),
        ({"Sub-CG": "Life Sciences"}, "Revenue de Life Sciences", {"Sub-CG": "LS"}),
        ({"Industry": "Retail"}, "Revenue de Retail", {"Sub-CG": "RTL"}),
        ({"Industry": "Travel"}, "Revenue de Travel", {"Sub-CG": "TRV"}),
        ({"Ind": "Mobility"}, "Revenue de Mobility", {"Sub-CG": "MOBILITY"}),
        (
            {"Industry": "Industrial"},
            "Revenue de Industrial",
            {"Sub-CG": ["A&D", "AUTO SUPP", "I&S", "IE", "MOBILITY"]},
        ),
        # the user names the PRD field: keep it
        (
            {"Industry Segment": "Life Sciences"},
            "Revenue del Industry segment Life Sciences",
            {"Industry Segment": "Life Sciences"},
        ),
        ({"Industry": "LS"}, "Revenue del campo Industry = LS", {"Industry": "LS"}),
        # an existing, different Sub-CG is never overwritten
        (
            {"Sub-CG": "Top Client", "Industry": "Retail"},
            "Retail en Top Client",
            {"Sub-CG": "Top Client", "Industry": "Retail"},
        ),
    ],
)
def test_industry_words_map_to_sub_cg(filters, question, expected):
    assert normalize_industry_filters(filters, question) == expected


def test_planner_industry_filter_is_remapped_end_to_end(data, tmp_path):  # noqa: F811
    cli = FakeCli(plan_json(perimeter={"lens": None, "filters": {"Industry Segment": "Life Sciences"}}))
    r = ask("¿Cuánto Revenue tiene Life Sciences?", cli, data, tmp_path)
    assert r.verified, r.meta["reasons"]
    assert r.meta["plan"]["perimeter"]["filters"] == {"Sub-CG": "LS"}
    assert (
        r.answer_md.rstrip().endswith("*Perímetro: Sub-CG = LS · Sep FY27 (mes)*")
        or "Perímetro: Sub-CG = LS" in r.answer_md
    )
    assert all(c["subtitle"].startswith("Sub-CG = LS") for c in r.components)


def test_footer_is_deterministic_and_states_no_filters(data, tmp_path):  # noqa: F811
    r = ask("¿Revenue?", FakeCli(plan_json(), writer=lambda _u: "Revenue **1,00 k$**"), data, tmp_path)
    assert "todo el cierre (sin filtros)" in r.answer_md.splitlines()[-1] and "(mes)" in r.answer_md


def test_perimeter_text_small_accounts_label_and_skips_sin_fuente():
    p = Plan.model_validate({"intent": "valor", "perimeter": {"filters": {"Sub-CG": "0"}}})
    assert perimeter_text(p, "Sep FY27") == "Sub-CG = Pequeñas cuentas (sin cliente) · Sep FY27 (mes)"
    assert perimeter_text(Plan.model_validate({"intent": "sin_fuente"}), "Sep FY27") is None


def test_planner_timeout_retries_once_and_logs(data, tmp_path):  # noqa: F811
    inner = FakeCli(plan_json())
    state = {"n": 0}

    def flaky(cmd, **kw):
        if "**Planner**" in cmd[cmd.index("--system-prompt") + 1] and state["n"] == 0:
            state["n"] = 1
            raise subprocess.TimeoutExpired(cmd, 30)
        return inner(cmd, **kw)

    r = ask("¿Revenue?", flaky, data, tmp_path)
    assert r.verified and r.meta["planner_timeouts"] == 1
    assert "planner_timeout" in [s["step"] for s in r.meta["steps"]]


def test_planner_double_timeout_gives_friendly_split_message(data, tmp_path):  # noqa: F811
    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 30)

    r = ask("¿Cuánto Revenue tiene LS y qué explica la desviación de Sales?", boom, data, tmp_path)
    assert r.error is None and r.verified
    assert "La pregunta es compleja" in r.answer_md and "1) ¿Cuánto Revenue tiene LS?" in r.answer_md
    assert r.meta["planner_timeouts"] == 3  # three attempts (round 5)
    assert "dividirla" in complex_question_message("hola")


def test_timeouts_and_total_budget():
    assert L.PLANNER_TIMEOUT_S == 30 and L.PLANNER_RETRIES == 2 and L.TOTAL_TIMEOUT_S == 75
    assert issubclass(L.LlmTimeout, L.LlmUnavailable)
    _ = SimpleNamespace


def test_puente_and_ranking_drill_to_clients(data, tmp_path):  # noqa: F811
    cli = FakeCli(plan_json(intent="puente_desviacion", metrics=["Revenue"]))
    r = ask("¿De qué clientes depende la desviación de Revenue?", cli, data, tmp_path)
    assert r.verified, r.meta["reasons"]
    assert r.meta["requests"] > 1  # main + client drills
    assert "Dentro de " in cli.calls[-1]["user"] and "los clientes que más pesan" in cli.calls[-1]["user"]
    cli = FakeCli(
        plan_json(intent="ranking_desviacion", metrics=["Sales B/(W) Plan"], group_by=["Sub-CG"], n=2)
    )
    r = ask("peores Sub-CG por desviación de Sales", cli, data, tmp_path)
    # a ranking is the engine's own sentence (no writer call): the client drill is in the answer itself
    assert r.verified and "los clientes que más pesan" in r.answer_md and r.meta["llm_calls"] == 1


def test_client_ranking_excludes_unassigned_bucket_and_says_so():
    from app.analysis.analyzer import analyze, is_small_accounts
    from app.analysis.contracts import Plan
    from tests.analysis.conftest import gathered, result

    assert is_small_accounts("Not Assigned") and is_small_accounts("0") and not is_small_accounts("ACCIONA")
    dim = "Master Client Level 1 Name"
    rows = [("Not Assigned", {"Revenue B/(W) Plan": -500.0}), ("A", {"Revenue B/(W) Plan": -70.0}),
            ("B", {"Revenue B/(W) Plan": -60.0}), ("C", {"Revenue B/(W) Plan": -50.0}),
            ("D", {"Revenue B/(W) Plan": -40.0})]  # fmt: skip
    res = result(["Revenue B/(W) Plan"], rows, {"Revenue B/(W) Plan": -720.0}, group_by=(dim,), order="asc")
    g = gathered(Plan(intent="ranking_desviacion", metrics=["Revenue B/(W) Plan"], n=3), res)
    (rk,) = [f for f in analyze(g) if f.kind == "ranking"]
    assert "Not Assigned" not in rk.text_hint.split("Excluye")[0]
    assert "1. A" in rk.text_hint and "3. C" in rk.text_hint and "D" not in rk.text_hint.split("Excluye")[0]
    assert rk.data["excluded_note"].startswith(
        "Excluye el cliente 'Not Assigned' (filas sin cliente asignado): −500,00 k$"
    )


def test_perimeter_text_names_the_client_slice_exactly():
    """g14: whole Master Client across Sub-CGs vs the Top Client perimeter are never the same sentence."""
    M = "Master Client Level 1 Name"
    whole = Plan.model_validate(
        {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {M: "SONAE GROUP"}}}
    )
    assert perimeter_text(whole, "Sep FY27") == "Cliente SONAE GROUP en todos los Sub-CG · Sep FY27 (mes)"
    top = Plan.model_validate({"intent": "valor", "metrics": ["Revenue"],
                               "perimeter": {"filters": {"Sub-CG": "Top Client", M: "SONAE GROUP"}}})  # fmt: skip
    assert perimeter_text(top, "Sep FY27") == "Top Client › SONAE GROUP · Sep FY27 (mes)"


def test_excluded_note_names_what_it_excludes():
    from app.analysis.analyzer import excluded_note

    assert excluded_note("Master Client Level 1 Name", "−5.545,28 k$") == (
        "Excluye el cliente 'Not Assigned' (filas sin cliente asignado): −5.545,28 k$."
    )
    assert excluded_note("Sub-CG", "−5.072,19 k$") == (
        "Excluye la cartera de pequeñas cuentas (Sub-CG 0): −5.072,19 k$."
    )
