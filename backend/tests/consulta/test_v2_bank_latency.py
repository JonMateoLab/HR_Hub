"""Latency (bank baseline 2026-10-28, p95 26,3 s -> target <= 20 s): the AskResult meta records the LLM-call count per
stage and the wall time per stage, `run_bank.py` writes them into every row, and the avoidable LLM calls are gone:
listings (ranking / comparison / composition / detail), counts, the committee agenda, glossary definitions and a
country comparison need no writer (some no planner); a repaired writer is counted twice.

TRACE: REQ FR-11 (TDS §7); NFR-06; ADR-0025; bank baseline 2026-10-28 (latency)
"""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import FIX, ask, ask_case


def test_run_bank_rows_carry_the_latency_meta():
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "evals" / "consulta" / "bank" / "run_bank.py"
    sys.path.insert(0, str(path.parents[3]))
    spec = importlib.util.spec_from_file_location("run_bank_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for key in (
        "llm_calls",
        "llm_by_stage",
        "llm_ms",
        "stage_ms",
        "skipped_llm",
        "writer_repaired",
        "writer_fallback",
    ):
        assert key in mod.META_KEYS


def test_consulta_result_carries_the_pipeline_meta(monkeypatch):
    from app.agents.consulta.v2 import pipeline
    from app.consulta import runner

    res = pipeline.AskResult(
        answer_md="x **1,00 k$**", verified=True, meta={"llm_calls": 2, "stage_ms": {"planner": 5}}
    )
    monkeypatch.setattr("app.agents.consulta.v2.answer_v2", lambda *a, **k: res)
    assert runner._run_v1_v2("q", {}, [], "v2").meta == {"llm_calls": 2, "stage_ms": {"planner": 5}}


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_meta_records_calls_and_times_per_stage(access, tmp_path):
    res, cli = ask(
        "¿Cuál es el Revenue de SPP?", access, tmp_path, {"intent": "valor", "metrics": ["Revenue"]}
    )
    m = res.meta
    assert (
        m["llm_by_stage"] == {"planner": 1, "writer": 1}
        and m["llm_calls"] == 2
        and cli.calls == ["planner", "writer"]
    )
    assert set(m["llm_ms"]) == {"planner", "writer"} and m["skipped_llm"] == []
    assert {"planner", "requester", "analyzer", "visualizer", "writer", "verifier"} <= set(m["stage_ms"])
    json.dumps(m, default=str)


@pytest.mark.data
def test_a_repaired_writer_counts_twice_and_a_writer_fallback_is_flagged(access, tmp_path):
    bad = lambda _u: "Revenue **99.999,00 k$**"  # noqa: E731
    res, _ = ask(
        "¿Cuál es el Revenue de SPP?",
        access,
        tmp_path,
        {"intent": "valor", "metrics": ["Revenue"]},
        writer=bad,
    )
    assert (
        res.meta["llm_by_stage"]["writer"] == 2
        and res.meta["writer_repaired"]
        and res.meta["writer_fallback"]
    )
    assert res.meta["stage_ms"]["writer"] >= 0


@pytest.mark.data
@pytest.mark.parametrize(
    ("case", "calls"),
    [
        ("CT-14", ["planner"]),  # count: the engine's sentence
        ("CG-13", ["planner"]),  # composition
        ("CL-08", ["planner"]),  # comparison
        ("MM-06", ["planner"]),  # detail table
        ("AD-19", ["planner"]),  # ranking
        ("CT-12", []),  # two countries: direct plan + listing
        ("MT-04", []),  # committee agenda: neither
        ("CT-07", []),  # glossary: neither
        ("AD-14", ["planner"]),  # «en euros»: the engine's sentence
        ("TC-23", []),  # compound condition: an honest answer, no LLM
        ("CG-10", ["planner", "writer"]),  # a narrative (bridge) keeps the writer
    ],
)
def test_avoidable_llm_calls_are_gone(access, tmp_path, case, calls):
    res, cli = ask_case(case, access, tmp_path)
    assert cli.calls == calls, (case, cli.calls)
    assert res.meta["llm_calls"] == len(calls)
    assert res.meta["skipped_llm"] == [s for s in ("planner", "writer") if s not in calls]


@pytest.mark.data
def test_engine_time_is_negligible_next_to_the_llm_calls(access, tmp_path):
    res, _ = ask_case("CG-13", access, tmp_path)
    engine_ms = sum(
        res.meta["stage_ms"].get(k, 0) for k in ("requester", "analyzer", "visualizer", "verifier")
    )
    assert engine_ms < 5000  # the p95 of the bank is the CLI wait, not the engine


def test_fixtures_cover_the_baseline_cases_used_here():
    assert {
        "CT-14",
        "CG-13",
        "CL-08",
        "MM-06",
        "AD-19",
        "CT-12",
        "MT-04",
        "CT-07",
        "AD-14",
        "TC-23",
        "CG-10",
    } <= set(FIX)
