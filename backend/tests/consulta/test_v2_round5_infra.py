"""Round 5 (qset 2026-10-29), INFRA: 9 turns lost to CLI STALLS (both planner attempts ran the full 30 s, the same questions answered in 5 s minutes
later) and 2 to a stalled writer («tiempo de espera agotado (40 s)», no answer). Policy: planner attempts of 15 / 20 / 25 s (3 tries), and a
stalled writer falls back to the engine's own sentences.

TRACE: REQ FR-11; NFR-06; ADR-0025; qset round 5 (S058-S060, M27, M35)
"""

from __future__ import annotations

import subprocess

import pytest

from app.agents.consulta.v2 import llm as L
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import FakeCli


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def test_planner_attempts_are_cut_early_and_total_fits_the_budget():
    assert L.PLANNER_ATTEMPT_S == (15, 20, 25) and sum(L.PLANNER_ATTEMPT_S) < L.TOTAL_TIMEOUT_S
    assert len(L.PLANNER_ATTEMPT_S) == L.PLANNER_RETRIES + 1


@pytest.mark.data
def test_a_planner_that_stalls_twice_is_retried_a_third_time(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {}}}
    inner, seen = FakeCli(plan), []

    def flaky(cmd, **kw):
        sysp = cmd[cmd.index("--system-prompt") + 1]
        if "**Planner**" in sysp:
            seen.append(kw["timeout"])
            if len(seen) < 3:
                raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        return inner(cmd, **kw)

    from app.agents.consulta.v2.pipeline import answer_v2

    res = answer_v2("¿Cuánto Revenue hay?", {}, None, run=flaky, claude_bin="/bin/claude", data=access, work_dir=tmp_path, log_path=tmp_path / "l.jsonl")
    assert res.verified and seen == [15, 20, 25]


@pytest.mark.data
def test_a_stalled_writer_falls_back_to_the_engine_sentences(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {}}}
    inner = FakeCli(plan)

    def writer_stalls(cmd, **kw):
        if "**Planner**" not in cmd[cmd.index("--system-prompt") + 1]:
            raise subprocess.TimeoutExpired(cmd, 40)
        return inner(cmd, **kw)

    from app.agents.consulta.v2.pipeline import answer_v2

    res = answer_v2("¿Cuánto Revenue hay?", {}, None, run=writer_stalls, claude_bin="/bin/claude", data=access, work_dir=tmp_path, log_path=tmp_path / "l.jsonl")
    assert res.error is None and res.verified and "68.491,32" in res.answer_md and res.meta["writer_timeout"]
