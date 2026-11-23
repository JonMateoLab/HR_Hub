"""Consulta agent: `claude -p` headless + MCP server `spp` -> verified answer (TDS §7, FR-11, FR-13).

``answer()`` never raises for operational failures: a missing CLI, a timeout or a CLI error come back as
``AskResult(error="Consulta no disponible: <motivo>")`` (no silent fallback, TDS §12); an answer whose figures,
components or tables fail verification comes back with ``verified=False`` (the API hides it).

TRACE: REQ FR-11, FR-13 (TDS §7, §12); NFR-06, NFR-07; ADR-0006, ADR-0007
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.agents.consulta import verify as V
from app.agents.consulta.semantic import render_vocabulary
from app.agents.consulta.server import ALLOWED_TOOLS
from app.agents.consulta.session import ENV_QUESTION_ID, ENV_SESSION_FILE, read_session
from app.paths import BACKEND_DIR, DATA_DIR

PROMPT_VERSION = "v1"
PROMPT_PATH = Path(__file__).parent / "prompts" / PROMPT_VERSION / "system.md"
MCP_CONFIG = BACKEND_DIR / "config" / "mcp.json"
TIMEOUT_S = 60
DEFAULT_MODEL = "sonnet"
MAX_BUDGET_USD = "0.25"
UNAVAILABLE = "Consulta no disponible: "
MAX_HISTORY_TURNS = 6
MAX_HISTORY_CHARS = 1200


@dataclass
class AskResult:
    answer_md: str = ""
    charts: list[dict[str, Any]] = field(default_factory=list)  # components of type "chart" (back-compat)
    components: list[dict[str, Any]] = field(default_factory=list)  # chart | table | kpi | alert_list
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # [{"tool", "args"}]
    verified: bool = False
    error: str | None = None
    meta: dict[str, Any] = field(
        default_factory=dict
    )  # question_id, latency_s, cost_usd, reasons, prompt_version


@lru_cache(maxsize=1)
def load_system_prompt() -> str:
    """System prompt v1 with the business vocabulary rendered from config/semantic_layer.yaml."""
    raw = PROMPT_PATH.read_text(encoding="utf-8")
    body = re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.S)
    return body.replace("{{VOCABULARIO}}", render_vocabulary()).strip()


def _turn(t: Any) -> tuple[str, str | None]:
    if isinstance(t, dict):
        return str(t.get("question", "")), t.get("answer_md")
    return str(t[0]), (t[1] if len(t) > 1 else None)


def build_user_prompt(question: str, context: dict[str, Any] | None, history: Sequence[Any] | None) -> str:
    parts: list[str] = []
    if context:
        ctx = ", ".join(f"{k}: {v}" for k, v in context.items() if v)
        if ctx:
            parts.append(f"<contexto_portal>{ctx}</contexto_portal>")
    turns = [_turn(t) for t in (history or [])][-MAX_HISTORY_TURNS:]
    if turns:
        lines = []
        for q, a in turns:
            lines.append(f"P: {q}")
            if a:
                lines.append(f"R: {a[:MAX_HISTORY_CHARS]}")
        parts.append(
            "<conversacion_previa>\n(Solo para entender referencias como «y en ese cliente»; NO es fuente de cifras: "
            "vuelve a consultar las herramientas.)\n" + "\n".join(lines) + "\n</conversacion_previa>"
        )
    parts.append(f"Pregunta: {question}")
    return "\n\n".join(parts)


def build_command(claude_bin: str, system_prompt: str, model: str = DEFAULT_MODEL) -> list[str]:
    """The exact CLI invocation (prompt goes on stdin). Flags verified against `claude --help` 2.1.x."""
    return [
        claude_bin,
        "-p",
        "--output-format",
        "json",
        "--mcp-config",
        str(MCP_CONFIG),
        "--strict-mcp-config",
        "--allowedTools",
        ",".join(ALLOWED_TOOLS),
        "--tools",
        "",
        "--permission-mode",
        "dontAsk",
        "--system-prompt",
        system_prompt,
        "--disable-slash-commands",
        "--no-session-persistence",
        "--model",
        model,
        "--max-budget-usd",
        MAX_BUDGET_USD,
    ]


class McpServerError(RuntimeError):
    pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def start_mcp_server(
    env: dict[str, str], port: int, log: Path, wait_s: float = 25.0
) -> subprocess.Popen[bytes]:
    """Launches the `spp` MCP server on 127.0.0.1:port (one process per question = one session registry) and waits
    until it accepts connections. The managed Claude Code policy allows localhost URLs, not unnamed stdio servers."""
    cmd = [sys.executable, "-m", "app.agents.consulta.server", "--http", str(port)]
    with log.open("wb") as lf:
        proc = subprocess.Popen(
            cmd, env={**env, "PYTHONPATH": str(BACKEND_DIR)}, cwd=BACKEND_DIR, stdout=lf, stderr=lf
        )
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise McpServerError(f"el servidor MCP terminó al arrancar (código {proc.returncode})")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return proc
        except OSError:
            time.sleep(0.15)
    proc.terminate()
    raise McpServerError("el servidor MCP no arrancó a tiempo")


def _unavailable(reason: str, meta: dict[str, Any]) -> AskResult:
    return AskResult(error=f"{UNAVAILABLE}{reason}", verified=False, meta=meta)


def answer(
    question: str,
    context: dict[str, Any] | None = None,
    history: Sequence[Any] | None = None,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    claude_bin: str | None = None,
    timeout: int = TIMEOUT_S,
    model: str | None = None,
    work_dir: Path | None = None,
    start_server: Callable[[dict[str, str], int, Path], Any] = start_mcp_server,
) -> AskResult:
    """Answers `question` with `claude -p` + the `spp` MCP tools and verifies the result.

    context: portal context (e.g. {"lens": "cg-lead"}); history: previous turns as (question, answer_md) tuples or
    dicts with `question` / `answer_md`. Returns AskResult(answer_md, charts, components, tool_calls, verified, error).
    """
    qid = uuid.uuid4().hex[:12]
    meta: dict[str, Any] = {"question_id": qid, "prompt_version": PROMPT_VERSION}
    bin_ = claude_bin or os.environ.get("SPP_CLAUDE_BIN") or shutil.which("claude")
    if not bin_:
        return _unavailable("el CLI `claude` no está instalado o no está en el PATH", meta)

    tmp = Path(tempfile.mkdtemp(prefix="spp-consulta-", dir=work_dir))
    session_file = tmp / "session.jsonl"
    port = _free_port()
    env = {
        **os.environ,
        "SPP_MCP_PORT": str(port),
        "SPP_PYTHON": sys.executable,
        "SPP_BACKEND_DIR": str(BACKEND_DIR),
        "SPP_DATA_DIR": str(DATA_DIR),
        ENV_SESSION_FILE: str(session_file),
        ENV_QUESTION_ID: qid,
    }
    cmd = build_command(
        bin_, load_system_prompt(), model or os.environ.get("SPP_CONSULTA_MODEL", DEFAULT_MODEL)
    )
    t0 = time.monotonic()
    server = None
    try:
        server = start_server(env, port, tmp / "mcp-server.log")
    except McpServerError as e:
        return _unavailable(str(e), meta)
    try:
        remaining = max(5, int(timeout - (time.monotonic() - t0)))
        proc = run(
            cmd,
            input=build_user_prompt(question, context, history),
            capture_output=True,
            text=True,
            timeout=remaining,
            cwd=tmp,  # empty dir: no project CLAUDE.md is auto-discovered
            env=env,
        )
    except subprocess.TimeoutExpired:
        return _unavailable(f"tiempo de espera agotado ({timeout} s)", meta)
    except FileNotFoundError:
        return _unavailable("el CLI `claude` no está instalado", meta)
    except OSError as e:
        return _unavailable(f"no se pudo lanzar el CLI ({e.__class__.__name__})", meta)
    finally:
        if server is not None and hasattr(server, "terminate"):
            server.terminate()
    meta["latency_s"] = round(time.monotonic() - t0, 2)

    out = (proc.stdout or "").strip()
    try:
        payload = json.loads(out)
    except ValueError:
        tail = (proc.stderr or out or "sin salida")[-300:].strip()
        return _unavailable(f"el CLI no devolvió JSON (código {proc.returncode}): {tail}", meta)
    if not isinstance(payload, dict):
        return _unavailable("respuesta del CLI inesperada", meta)
    meta["cost_usd"] = payload.get("total_cost_usd")
    if proc.returncode != 0 or payload.get("is_error"):
        why = str(payload.get("result") or payload.get("subtype") or (proc.stderr or "error del CLI"))[:300]
        return _unavailable(why, meta)

    answer_md = str(payload.get("result") or "").strip()
    calls = read_session(session_file)
    registry: dict[str, dict[str, Any]] = {}
    for c in calls:
        comp = (c.get("result") or {}).get("component")
        if isinstance(comp, dict) and "id" in comp:
            registry[comp["id"]] = comp
    ver = V.verify(answer_md, calls, registry, question)
    comps = [registry[i] for i in ver.component_ids]
    meta["reasons"] = ver.reasons
    return AskResult(
        answer_md=answer_md,
        charts=[c for c in comps if c.get("type") == "chart"],
        components=comps,
        tool_calls=[{"tool": c["tool"], "args": c.get("args")} for c in calls],
        verified=ver.ok and bool(answer_md),
        error=None,
        meta=meta,
    )
