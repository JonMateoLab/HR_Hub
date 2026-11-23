"""Consulta's CLI calls never load the operator's own Claude Code configuration.

Without `--setting-sources ""` the user's global CLAUDE.md, settings and hooks reached the model on every planner,
writer and translator call (~4,3k tokens of unrelated instructions, ~3 s), measured 2026-10-29.
"""

from __future__ import annotations

from app.agents.consulta.v2.llm import build_command


def _isolated(cmd: list[str]) -> bool:
    i = cmd.index("--setting-sources")
    return cmd[i + 1] == ""


def test_v2_planner_and_writer_calls_are_isolated():
    assert _isolated(build_command("claude", "sys", "haiku", "0.10"))


def test_v3_translator_call_is_isolated():
    from app.agents.consulta.v4.translate.backends import TranslatorConfig, build_cli_command

    assert _isolated(build_cli_command(TranslatorConfig(), "sys", "{}"))


def test_a_transient_not_logged_in_is_retried_and_a_real_error_is_not(monkeypatch):
    """Concurrent CLI calls sometimes answer «Not logged in» with a valid session (2026-11-03): retried, bounded."""
    import json
    from types import SimpleNamespace

    from app.agents.consulta.v2 import llm as L

    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    calls = []

    def flaky(cmd, **kw):
        calls.append(1)
        if len(calls) < 3:
            return SimpleNamespace(stdout=json.dumps({"is_error": True, "result": "Not logged in · Please run /login"}),
                                   stderr="", returncode=1)  # fmt: skip
        return SimpleNamespace(
            stdout=json.dumps({"result": "ok", "is_error": False}), stderr="", returncode=0
        )

    payload, _ = L.run_cli(["claude"], "hola", timeout=30, run=flaky)
    assert payload["result"] == "ok" and len(calls) == 3
    calls.clear()

    def broken(cmd, **kw):
        calls.append(1)
        return SimpleNamespace(
            stdout=json.dumps({"is_error": True, "result": "invalid model"}), stderr="", returncode=1
        )

    import pytest

    with pytest.raises(L.LlmUnavailable):
        L.run_cli(["claude"], "hola", timeout=30, run=broken)
    assert len(calls) == 1  # a real error is never retried

    calls.clear()

    def always_out(cmd, **kw):
        calls.append(1)
        return SimpleNamespace(
            stdout=json.dumps({"is_error": True, "result": "Not logged in"}), stderr="", returncode=1
        )

    with pytest.raises(L.LlmUnavailable):
        L.run_cli(["claude"], "hola", timeout=30, run=always_out)
    assert len(calls) == L.AUTH_RETRIES + 1  # bounded


def test_the_machine_wide_slots_cap_concurrent_cli_calls(monkeypatch, tmp_path):
    """Too many `claude` children at once (API + gate runs) made the CLI answer «Not logged in» (2026-11-03)."""
    import pytest

    from app.agents.consulta.v2 import llm as L

    monkeypatch.setattr(L, "_SLOT_DIR", tmp_path)
    monkeypatch.setattr(L, "MACHINE_SLOTS", 2)
    with L.machine_slot(1) as a, L.machine_slot(1) as b:
        assert {a, b} == {0, 1}
        with pytest.raises(L.LlmUnavailable) as e, L.machine_slot(0.2):
            pass
        assert e.value.kind == "busy"
    with L.machine_slot(1) as c:  # released when the calls end
        assert c == 0
