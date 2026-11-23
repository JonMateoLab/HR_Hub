"""`claude -p` runner for the two LLM steps of Consulta v2 (Planner, Writer).

Both steps get ONLY text: `--tools ""` (no built-ins), `--strict-mcp-config` with no `--mcp-config` (no MCP at
all: data access is in-process, the managed policy blocks unnamed stdio servers anyway), no session persistence,
a per-call budget cap and a hard timeout. The prompt goes on stdin; cwd is an empty temp dir.

TRACE: REQ FR-11 (TDS §7, §12); NFR-06; ADR-0004, ADR-0025
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

if sys.platform == "win32":  # the project was written on macOS; Windows has no fcntl / getuid
    import msvcrt
else:
    import fcntl

# Review 2026-10-27 (A5): the planner hit its 20 s cap 4 times on compound questions. It now gets 30 s and ONE
# automatic retry on timeout; the total moves 60 -> 75 s so a retried planner still leaves the writer a window.
# Round 5 (qset 2026-10-29, 9 INFRA turns): every planner timeout was a STALL of the CLI (both attempts ran the full 30 s; the same
# questions answered in 5 s minutes later). A stalled call is cut early and retried: 15 / 20 / 25 s attempts (a legitimate planner
# call takes 5-10 s, compound ones up to ~20) instead of 30 / 30, so two stalls no longer end in the canned «divide la pregunta».
# The defaults fit the production planner (Haiku). An evaluation of a slower / dearer planner model (Sonnet, Opus: ADR-0038
# D-V3-1) overrides them through the environment so it measures the model's answers, not its timeouts or budget cap.
PLANNER_TIMEOUT_S = int(os.environ.get("SPP_CONSULTA_PLANNER_TIMEOUT_S", "30"))
PLANNER_RETRIES = 2
PLANNER_ATTEMPT_S = tuple(
    int(x) for x in os.environ.get("SPP_CONSULTA_PLANNER_ATTEMPT_S", "15,20,25").split(",")
)
WRITER_TIMEOUT_S = 40
TOTAL_TIMEOUT_S = int(os.environ.get("SPP_CONSULTA_TOTAL_TIMEOUT_S", "75"))
PLANNER_BUDGET_USD = os.environ.get("SPP_CONSULTA_PLANNER_BUDGET_USD", "0.10")
WRITER_BUDGET_USD = "0.20"

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


log = logging.getLogger(__name__)

# M2 (security audit 2026-10-30): what reaches the user, the 503 body and the stored turn is ONE of these. The CLI's own
# text (stderr, `result`, a JSON tail: paths, account hints, flags) goes to the server log only, in `detail`.
REASON_NO_ANSWER = "el servicio de IA no respondió"
REASON_TIMEOUT = "tiempo de espera agotado"
REASON_UNAVAILABLE = "el servicio de IA no está disponible"
REASON_BUSY = "el servicio de IA está ocupado; reintenta en unos segundos"
USER_REASONS = frozenset({REASON_NO_ANSWER, REASON_TIMEOUT, REASON_UNAVAILABLE, REASON_BUSY})


class LlmUnavailable(RuntimeError):
    """CLI missing / timeout / CLI error: surfaced as `Consulta no disponible: <motivo>` (no silent fallback).

    `str(e)` and `.reason` are always one of USER_REASONS (anything else is demoted to `.detail`); `.kind` is the
    machine-readable cause the trace records (cli_missing, spawn_failed, bad_json, cli_error, unexpected, timeout, busy)."""

    default_reason = REASON_UNAVAILABLE
    default_kind = "unavailable"

    def __init__(self, reason: str | None = None, *, kind: str | None = None, detail: str | None = None):
        if reason in USER_REASONS:
            self.reason = reason
        else:
            self.reason = self.default_reason
            detail = detail or reason
        self.kind = kind or self.default_kind
        self.detail = detail
        super().__init__(self.reason)


class LlmTimeout(LlmUnavailable):
    """The CLI call exceeded its timeout (retryable for the planner; logged by the pipeline)."""

    default_reason = REASON_TIMEOUT
    default_kind = "timeout"


@dataclass
class LlmResult:
    text: str
    cost_usd: float | None
    ms: int


def build_command(claude_bin: str, system_prompt: str, model: str, budget_usd: str) -> list[str]:
    return [
        claude_bin,
        "-p",
        "--output-format",
        "json",
        "--strict-mcp-config",
        "--tools",
        "",
        "--permission-mode",
        "dontAsk",
        "--system-prompt",
        system_prompt,
        "--disable-slash-commands",
        # isolate the call from the operator's own Claude Code configuration: without this the user's global
        # CLAUDE.md, settings and hooks (~4,3k tokens, unrelated instructions) reach the model on every call and add ~3 s
        "--setting-sources",
        "",
        "--no-session-persistence",
        "--model",
        model,
        "--max-budget-usd",
        budget_usd,
    ]


# Process-wide cap on concurrent `claude -p` children (a turn can trigger ~4 calls; M3). Waiting for a slot counts
# against the call's own timeout, so a saturated server answers "ocupado" instead of queueing forever.
MAX_CONCURRENT_CLI = int(os.environ.get("SPP_CONSULTA_MAX_CONCURRENT_CLI", "4"))
_cli_slots = threading.BoundedSemaphore(MAX_CONCURRENT_CLI)
# Machine-wide cap across processes (API, gate runs, shadow): too many `claude` children at once make the CLI answer
# «Not logged in» with a valid session (2026-11-03, load 15+). One lock file per slot, released when the call ends.
MACHINE_SLOTS = int(os.environ.get("SPP_CLAUDE_MACHINE_SLOTS", "4"))
_SLOT_DIR = Path(
    os.environ.get(
        "SPP_CLAUDE_SLOT_DIR",
        Path(tempfile.gettempdir()) / f"spp-claude-slots-{os.getuid() if sys.platform != 'win32' else 'win'}",
    )
)


def _try_lock(f) -> bool:
    """Non-blocking exclusive lock on the slot file; False when another process holds it."""
    try:
        if sys.platform == "win32":
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(f) -> None:
    if sys.platform == "win32":
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def machine_slot(timeout: float):
    """Holds one of MACHINE_SLOTS lock files for the duration of a CLI call; LlmUnavailable(busy) after `timeout`."""
    _SLOT_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    deadline = time.monotonic() + max(1.0, timeout)
    while True:
        for i in range(max(1, MACHINE_SLOTS)):
            f = open(_SLOT_DIR / f"slot{i}.lock", "a+")  # noqa: SIM115  closed in finally / on failure
            if not _try_lock(f):
                f.close()
                continue
            try:
                yield i
            finally:
                _unlock(f)
                f.close()
            return
        if time.monotonic() >= deadline:
            raise LlmUnavailable(REASON_BUSY, kind="busy", detail="no machine-wide CLI slot")
        time.sleep(0.1)


def safe_empty_cwd() -> Path:
    """A FIXED, empty, private directory for the child: ~/.cache/spp-monitor/empty, 0o700 and owned by us (never a
    shared /tmp path another local user could pre-create). The fixed path keeps the prompt prefix byte-stable."""
    d = Path.home() / ".cache" / "spp-monitor" / "empty"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if sys.platform == "win32":  # no uid / mode bits: the per-user profile ACL is the privacy boundary
        return d
    st = d.stat()
    if st.st_uid != os.getuid():
        raise LlmUnavailable(kind="unsafe_cwd", detail=f"{d} is owned by uid {st.st_uid}, not by us")
    if st.st_mode & 0o077:
        d.chmod(0o700)
    return d


# Concurrent `claude -p` calls sometimes fail with «Not logged in» although the session is valid (seen 2026-11-03 under
# parallel gate runs and the portal): a transient auth read, not a real logout. Retried a little, within the budget.
_AUTH_FLAKE = re.compile(r"not logged in", re.I)
AUTH_RETRIES = 2


def run_cli(
    cmd: list[str], user_prompt: str, *, timeout: float, cwd: Path | None = None, run: Runner = subprocess.run
) -> tuple[dict, int]:
    """Run one `claude -p` call and return (JSON payload, ms). Every failure is an `LlmUnavailable` whose user-facing
    text is a closed reason; the CLI's own output is logged here, never raised to the user."""
    t0 = time.monotonic()
    for attempt in range(AUTH_RETRIES + 1):
        try:
            payload, ms = _run_cli_once(cmd, user_prompt, timeout=timeout, cwd=cwd, run=run)
            return payload, int((time.monotonic() - t0) * 1000) if attempt else ms
        except LlmUnavailable as e:
            elapsed = time.monotonic() - t0
            if attempt >= AUTH_RETRIES or not _AUTH_FLAKE.search(e.detail or "") or elapsed + 2 > timeout:
                raise
            log.warning("claude CLI «Not logged in» (attempt %d): retrying", attempt + 1)
            time.sleep(1.0 * (attempt + 1))  # let the other CLI children finish their auth read
    raise AssertionError("unreachable")  # pragma: no cover


def _run_cli_once(
    cmd: list[str], user_prompt: str, *, timeout: float, cwd: Path | None, run: Runner
) -> tuple[dict, int]:
    if not _cli_slots.acquire(timeout=max(3, timeout)):
        raise LlmUnavailable(REASON_BUSY, kind="busy")
    t0 = time.monotonic()
    try:
        try:
            with machine_slot(timeout):
                proc = run(
                    cmd, input=user_prompt, capture_output=True, text=True, timeout=max(3, timeout),
                    cwd=cwd or safe_empty_cwd(),
                )  # fmt: skip
        except subprocess.TimeoutExpired as e:
            raise LlmTimeout(kind="timeout", detail=f"timeout {int(timeout)} s") from e
        except FileNotFoundError as e:
            raise LlmUnavailable(kind="cli_missing", detail="claude binary not found") from e
        except OSError as e:
            raise LlmUnavailable(kind="spawn_failed", detail=f"spawn failed: {e!r}") from e
    finally:
        _cli_slots.release()
    ms = int((time.monotonic() - t0) * 1000)
    out = (proc.stdout or "").strip()
    try:
        payload = json.loads(out)
    except ValueError as e:
        tail = (proc.stderr or out or "no output")[-300:].strip()
        raise LlmUnavailable(
            REASON_NO_ANSWER,
            kind="bad_json",
            detail=f"CLI did not return JSON (code {proc.returncode}): {tail}",
        ) from e
    if not isinstance(payload, dict):
        raise LlmUnavailable(REASON_NO_ANSWER, kind="unexpected", detail="CLI payload is not an object")
    if proc.returncode != 0 or payload.get("is_error"):
        why = str(payload.get("result") or payload.get("subtype") or proc.stderr or "CLI error")[:300]
        raise LlmUnavailable(REASON_NO_ANSWER, kind="cli_error", detail=f"code {proc.returncode}: {why}")
    return payload, ms


def call_llm(
    claude_bin: str,
    system_prompt: str,
    user_prompt: str,
    *,
    model: str,
    budget_usd: str,
    timeout: float,
    cwd: Path,
    run: Runner = subprocess.run,
) -> LlmResult:
    cmd = build_command(claude_bin, system_prompt, model, budget_usd)
    try:
        payload, ms = run_cli(cmd, user_prompt, timeout=timeout, cwd=cwd, run=run)
    except LlmUnavailable as e:
        log.warning("claude CLI call failed (%s): %s", e.kind, e.detail or e.reason)
        raise
    return LlmResult(str(payload.get("result") or "").strip(), payload.get("total_cost_usd"), ms)
