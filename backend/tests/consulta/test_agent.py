"""answer(): CLI invocation built correctly (mock subprocess), no silent fallback, verification wiring, prompt.

TRACE: REQ FR-11 (TDS §7, §12); NFR-06; TC: CLI invocation, CLI missing / timeout / error
"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

from app.agents.consulta import agent as A
from app.agents.consulta.server import ALLOWED_TOOLS, TOOL_NAMES
from app.agents.consulta.session import ENV_SESSION_FILE


def fake_run(result_text: str, calls: list[dict] | None = None, *, returncode=0, is_error=False, record=None):
    def run(cmd, **kw):
        if record is not None:
            record.update(cmd=cmd, **kw)
        sf = kw["env"][ENV_SESSION_FILE]
        with open(sf, "w", encoding="utf-8") as f:
            for i, c in enumerate(calls or [], 1):
                f.write(json.dumps({"seq": i, **c}) + "\n")
        out = json.dumps({"result": result_text, "is_error": is_error, "total_cost_usd": 0.01})
        return SimpleNamespace(stdout=out, stderr="", returncode=returncode)

    return run


KPI_CALL = {
    "tool": "get_kpis",
    "args": {"filters": {}},
    "result": {"kpis": {"Revenue": {"value": 68491.32, "unit": "k$", "display": "68.491,32 k$"}}},
}
CHART_CALL = {
    "tool": "make_chart",
    "args": {},
    "result": {"component_id": "ch_ab", "component": {"id": "ch_ab", "type": "chart", "series": []}},
}


def stub_server(env, port, log):
    return None


def ask(q="¿Revenue?", run=None, **kw):
    return A.answer(q, run=run, claude_bin="/bin/claude", start_server=stub_server, **kw)


def test_command_flags_restrict_tools_and_use_the_spp_mcp(tmp_path):
    rec: dict = {}
    r = ask(run=fake_run("Revenue **68.491,32 k$**", [KPI_CALL], record=rec), work_dir=tmp_path)
    cmd = rec["cmd"]
    assert cmd[:2] == ["/bin/claude", "-p"]
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert cmd[cmd.index("--mcp-config") + 1].replace("\\", "/").endswith("config/mcp.json") and "--strict-mcp-config" in cmd
    allowed = cmd[cmd.index("--allowedTools") + 1].split(",")
    assert allowed == list(ALLOWED_TOOLS) and all(a.startswith("mcp__spp__") for a in allowed)
    assert {a.removeprefix("mcp__spp__") for a in allowed} == set(TOOL_NAMES)
    assert cmd[cmd.index("--tools") + 1] == ""  # no built-in tools (Bash, Read, ...)
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
    assert "--no-session-persistence" in cmd and "--system-prompt" in cmd
    assert rec["timeout"] <= 60 and rec["input"].endswith("Pregunta: ¿Revenue?")
    assert rec["env"]["SPP_MCP_PORT"].isdigit() and rec["env"][ENV_SESSION_FILE]
    assert r.verified and r.error is None and r.tool_calls == [{"tool": "get_kpis", "args": {"filters": {}}}]


def test_unverified_number_is_flagged(tmp_path):
    r = ask(run=fake_run("Revenue **70.000,00 k$**", [KPI_CALL]), work_dir=tmp_path)
    assert r.verified is False and r.error is None and "70.000,00" in r.meta["reasons"][0]


def test_component_resolution_and_back_compat_charts(tmp_path):
    md = 'Mira\n```ui\n{"id": "ch_ab"}\n```\n68.491,32 k$'
    r = ask(run=fake_run(md, [KPI_CALL, CHART_CALL]), work_dir=tmp_path)
    assert (
        r.verified
        and [c["id"] for c in r.components] == ["ch_ab"]
        and [c["id"] for c in r.charts] == ["ch_ab"]
    )
    bad = ask(run=fake_run('```ui\n{"id": "nope"}\n```', [KPI_CALL]), work_dir=tmp_path)
    assert bad.verified is False and bad.components == []


def test_no_tools_and_no_figures_is_a_valid_refusal(tmp_path):
    r = ask(
        "¿pipeline Q4?",
        run=fake_run(
            "Sin fuente: este extracto (Book1, de MMS/MMB/MME) no incluye el pipeline de oportunidades; habría que añadirlo al extracto o conectar MME."
        ),
        work_dir=tmp_path,
    )
    assert r.verified and r.tool_calls == []


def test_cli_missing_is_explicit_error(monkeypatch):
    monkeypatch.setattr(A.shutil, "which", lambda _: None)
    monkeypatch.delenv("SPP_CLAUDE_BIN", raising=False)
    r = A.answer("x")
    assert r.verified is False and r.answer_md == "" and r.error.startswith("Consulta no disponible: ")


def test_timeout_is_explicit_error(tmp_path):
    def run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    r = ask(run=run, work_dir=tmp_path)
    assert r.error == "Consulta no disponible: tiempo de espera agotado (60 s)" and not r.verified


def test_cli_error_and_garbage_output_are_explicit_errors(tmp_path):
    r = ask(run=fake_run("Not logged in", is_error=True, returncode=1), work_dir=tmp_path)
    assert r.error.startswith("Consulta no disponible: ") and "Not logged in" in r.error
    r2 = ask(
        run=lambda cmd, **kw: SimpleNamespace(stdout="boom", stderr="x", returncode=2), work_dir=tmp_path
    )
    assert r2.error.startswith("Consulta no disponible: ") and not r2.verified


def test_mcp_server_failure_is_explicit_error(tmp_path):
    def boom(env, port, log):
        raise A.McpServerError("el servidor MCP no arrancó a tiempo")

    r = A.answer("x", claude_bin="/bin/claude", start_server=boom, work_dir=tmp_path, run=fake_run("x"))
    assert r.error == "Consulta no disponible: el servidor MCP no arrancó a tiempo"


def test_prompt_has_history_context_and_vocabulary_from_the_semantic_layer():
    p = A.build_user_prompt(
        "¿y en LS?",
        {"lens": "cg-lead"},
        [("¿Revenue?", "68.491,32 k$"), {"question": "q2", "answer_md": None}],
    )
    assert (
        "lens: cg-lead" in p
        and "P: ¿Revenue?" in p
        and "R: 68.491,32 k$" in p
        and "NO es fuente de cifras" in p
    )
    assert p.endswith("Pregunta: ¿y en LS?")
    sp = A.load_system_prompt()
    assert "{{" not in sp and "Master Client Level 1 Name" in sp and "Total CCI % Backlog" in sp
    assert sp.startswith("Eres **Consulta**") and "version:" not in sp  # frontmatter stripped
    assert "tablas Markdown con cifras" in sp and "```ui" in sp
