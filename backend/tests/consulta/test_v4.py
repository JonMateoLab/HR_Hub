"""Consulta v4: ONE merged engine on the v3 core (runner.run_v4). v2 is never called (ADR-0041 amended 2026-11-03).

TRACE: ADR-0041; ADR-0038 (version flag); design 20 §5
"""

from __future__ import annotations

import pytest

from app.consulta import runner as R
from app.consulta.runner import ConsultaResult, ConsultaUnavailable


def v3_res(outcome: str = "verified") -> ConsultaResult:
    ok = outcome in ("verified", "verified_with_assumption")
    return ConsultaResult(
        answer_md=f"v3 {outcome}", charts=[], tool_calls=[{"tool": "v3.plan"}], verified=ok, components=[],
        meta={"outcome": outcome}, engine="v3", plan_json={"p": "v3"}, state_json={"focus": "v3"}, outcome=outcome,
    )  # fmt: skip


@pytest.fixture()
def engines(monkeypatch):
    seen: dict[str, list] = {"v3": [], "v2": []}
    box: dict[str, object] = {"v3": v3_res()}

    def fake_v3(q, ctx, hist):
        seen["v3"].append((q, ctx, hist))
        r = box["v3"]
        if isinstance(r, Exception):
            raise r
        return r

    def fake_v2(*a, **k):
        seen["v2"].append(a)
        raise AssertionError("v4 must never call v2")

    monkeypatch.setattr(R, "_run_v3", fake_v3)
    monkeypatch.setattr(R, "_run_v1_v2", fake_v2)
    return seen, box


def test_v4_runs_one_engine_and_never_calls_v2(engines):
    seen, _ = engines
    res = R.run_v4("¿cuánto Revenue?", {"conversation_id": "c"}, [])
    assert res.engine == "v3" and res.verified and res.meta["v4"] == {"engine": "merged", "core": "v3"}
    assert len(seen["v3"]) == 1 and seen["v2"] == []
    # the full context, nothing stripped for another engine
    assert seen["v3"][0][1] == {"conversation_id": "c"}


def test_a_follow_up_stays_on_the_same_engine_and_state(engines):
    seen, _ = engines
    res = R.run_v4("¿cuánto suman?", {"_v3_state": {"focus": "x"}}, [("q0", "a0", {"p": "v3"})])
    assert res.state_json == {"focus": "v3"} and seen["v2"] == []
    assert seen["v3"][0][1]["_v3_state"] == {"focus": "x"}


@pytest.mark.parametrize("outcome", ["failed", "clarify", "honest_no"])
def test_a_non_verified_answer_is_served_as_is_no_fallback_engine(engines, outcome):
    _, box = engines
    box["v3"] = v3_res(outcome)
    res = R.run_v4("¿cuánto Revenue?", {}, [])
    assert res.outcome == outcome and res.engine == "v3"


def test_unavailable_is_a_503_not_a_switch_to_v2(engines):
    seen, box = engines
    box["v3"] = ConsultaUnavailable("Consulta no disponible: tiempo de espera agotado")
    with pytest.raises(ConsultaUnavailable):
        R.run_v4("¿cuánto Revenue?", {}, [])
    assert seen["v2"] == []


def test_the_dual_engine_router_is_gone():
    for name in ("v4_select", "v4_prefer", "v4_outcome", "_alt_view", "V4_PREV_KEY", "V4_PREFER_ENV"):
        assert not hasattr(R, name), name


def test_v4_is_the_only_version(monkeypatch):
    monkeypatch.setenv("SPP_CONSULTA_VERSION", "v2")  # a stale env var changes nothing
    assert R.consulta_version() == "v4"
    assert not hasattr(R, "effective_version") and not hasattr(R, "VERSIONS")
