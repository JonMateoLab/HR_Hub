"""H3 security round: closed LLM error reasons, concurrency cap, CLI cwd, rate limit, context whitelist (M2, M3, L2, L4).

TRACE: security audit 2026-10-30; ADR-0038
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import threading
import time

import pytest

from app.agents.consulta.v2 import llm as L


def _proc(stdout="", stderr="", code=0):
    return subprocess.CompletedProcess(["claude"], code, stdout, stderr)


SECRET = "/Users/someone/.claude/secret-account-hint sk-ant-XXXX"


@pytest.mark.parametrize(
    "runner",
    [
        lambda cmd, **kw: _proc(stdout="not json", stderr=SECRET, code=1),
        lambda cmd, **kw: _proc(stdout=json.dumps({"is_error": True, "result": SECRET}), code=1),
        lambda cmd, **kw: _proc(stdout=json.dumps([1]), stderr=SECRET),
    ],
)
def test_cli_text_never_reaches_the_user_reason(runner, tmp_path, caplog):
    with pytest.raises(L.LlmUnavailable) as ei:
        L.call_llm("claude", "s", "u", model="m", budget_usd="1", timeout=5, cwd=tmp_path, run=runner)
    e = ei.value
    assert str(e) in L.USER_REASONS and e.reason in L.USER_REASONS
    assert "secret" not in str(e) and "sk-ant" not in str(e)
    assert e.kind in {"bad_json", "cli_error", "unexpected"}


def test_detail_goes_to_the_server_log_only(tmp_path, caplog):
    run = lambda cmd, **kw: _proc(stdout="x", stderr=SECRET, code=1)  # noqa: E731
    with caplog.at_level("WARNING"), pytest.raises(L.LlmUnavailable):
        L.call_llm("claude", "s", "u", model="m", budget_usd="1", timeout=5, cwd=tmp_path, run=run)
    assert "secret-account-hint" in caplog.text


def test_free_text_reason_is_demoted_to_detail():
    e = L.LlmUnavailable("internal /path stuff")
    assert e.reason == L.REASON_UNAVAILABLE and e.detail == "internal /path stuff" and "path" not in str(e)
    t = L.LlmTimeout("tiempo de espera agotado (12 s)")
    assert t.reason == L.REASON_TIMEOUT and t.kind == "timeout"


def test_cli_concurrency_is_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "_cli_slots", threading.BoundedSemaphore(2))
    live, peak, lock = 0, 0, threading.Lock()

    def run(cmd, **kw):
        nonlocal live, peak
        with lock:
            live += 1
            peak = max(peak, live)
        time.sleep(0.05)
        with lock:
            live -= 1
        return _proc(stdout=json.dumps({"result": "ok"}))

    ts = [
        threading.Thread(target=L.call_llm, args=("c", "s", "u"),
                         kwargs=dict(model="m", budget_usd="1", timeout=5, cwd=tmp_path, run=run))
        for _ in range(8)
    ]  # fmt: skip
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert peak <= 2


def test_saturated_cap_answers_busy(tmp_path, monkeypatch):
    class Full:
        def acquire(self, timeout=None):
            return False

    monkeypatch.setattr(L, "_cli_slots", Full())
    with pytest.raises(L.LlmUnavailable) as ei:
        L.call_llm(
            "c", "s", "u", model="m", budget_usd="1", timeout=1, cwd=tmp_path, run=lambda *a, **k: None
        )
    assert ei.value.reason == L.REASON_BUSY and ei.value.kind == "busy"


def test_v3_builder_is_the_v2_builder_plus_json_schema():
    from app.agents.consulta.v4.translate.backends import TranslatorConfig, build_cli_command

    cfg = TranslatorConfig()
    cmd = build_cli_command(cfg, "SYS", '{"a":1}')
    base = L.build_command(cfg.claude_bin, "SYS", cfg.model, cfg.budget_usd)
    assert cmd[: len(base)] == base and cmd[len(base) :] == ["--json-schema", '{"a":1}']
    for flag, val in (("--tools", ""), ("--setting-sources", ""), ("--permission-mode", "dontAsk")):
        assert cmd[cmd.index(flag) + 1] == val
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"):
        assert flag in cmd
    assert "--mcp-config" not in cmd and "--dangerously-skip-permissions" not in cmd


_POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason="POSIX uid/mode semantics (cwd checks are skipped on Windows)")


@_POSIX_ONLY
def test_cli_cwd_is_private_and_owned(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    d = L.safe_empty_cwd()
    assert d == tmp_path / ".cache" / "spp-monitor" / "empty"
    assert stat.S_IMODE(d.stat().st_mode) == 0o700 and d.stat().st_uid == os.getuid()
    d.chmod(0o777)  # loosened by someone: tightened again, still ours
    assert stat.S_IMODE(L.safe_empty_cwd().stat().st_mode) == 0o700
    assert not list(d.iterdir())


@_POSIX_ONLY
def test_cli_cwd_owned_by_someone_else_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    L.safe_empty_cwd()
    monkeypatch.setattr(os, "getuid", lambda: 99999)
    with pytest.raises(L.LlmUnavailable) as ei:
        L.safe_empty_cwd()
    assert ei.value.kind == "unsafe_cwd"


# ---- API: rate limit and context whitelist
def test_rate_limiter_minute_and_day_windows():
    from app.api.ratelimit import AskLimiter

    now = [0.0]
    lim = AskLimiter(per_min=3, per_day=5, clock=lambda: now[0])
    assert [lim.check("a") for _ in range(3)] == [None] * 3
    wait, window = lim.check("a")
    assert window == "minuto" and 0 < wait <= 21
    assert lim.check("b") is None  # per user
    now[0] += 61
    assert lim.check("a") is None and lim.check("a") is None  # 5 used in the day
    wait, window = lim.check("a")
    assert window == "día"


def test_clean_context_whitelists_and_validates():
    from app.api.routers.consulta import clean_context

    got = clean_context(
        {
            "lens": "top-clients",
            "choice": "evil",
            "conversation_id": "other",
            "_v3_state": {"x": 1},
            "block": "NS",
            "note": "free text",
            "x": {"a": 1},
        }  # fmt: skip
    )
    assert got == {"lens": "top-clients", "block": "NS"}
    assert clean_context({"lens": "a b</menciones>"}) == {}
    assert clean_context({"lens": "x" * 41}) == {}
    assert clean_context({"lens": 3}) == {} and clean_context(None) == {}


def test_ask_context_size_is_capped():
    from pydantic import ValidationError

    from app.api.schemas import AskRequest

    AskRequest(question="q", context={"lens": "cg-lead"})
    with pytest.raises(ValidationError):
        AskRequest(question="q", context={"lens": "x" * 3000})
