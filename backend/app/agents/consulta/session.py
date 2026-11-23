"""Per-session registry and audit log of Consulta tool calls.

One `claude -p` run = one MCP server process = one session. Every call is (a) appended in full to the
session file (SPP_CONSULTA_SESSION_FILE) so ``answer()`` can verify the reply against the very results the
LLM saw, and (b) logged with a result hash only to data/logs/consulta.jsonl (TDS §7).

TRACE: REQ FR-11, FR-13 (TDS §7); NFR-07; ADR-0007
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.paths import DATA_DIR

ENV_SESSION_FILE = "SPP_CONSULTA_SESSION_FILE"
ENV_QUESTION_ID = "SPP_CONSULTA_QID"
LOG_PATH = DATA_DIR / "logs" / "consulta.jsonl"


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(canonical(obj).encode()).hexdigest()[:n]


def text_hash(text: str | None, n: int = 16) -> str | None:
    """The hash every log uses for a question (same as v3's `hash_text`): joinable across files, no text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n] if text else None


# Conversation coordinates of the turn being answered (design 20 WP-E): every v2 audit row carries them, so a
# follow-up that failed in production can be rebuilt from the log (which conversation, which turn, what came before).
# A ContextVar, not an argument: the pipeline writes rows from many places and none of them knows the conversation.
_TURN_LOG: ContextVar[dict[str, Any] | None] = ContextVar("consulta_turn_log", default=None)


def turn_log_fields() -> dict[str, Any]:
    """`conversation_id`, `turn_seq`, `prev_question_hash` (+ `prev_question` unless redacted) of the running turn; {} outside one."""
    return dict(_TURN_LOG.get() or {})


@contextmanager
def turn_log_context(
    conversation_id: str | None, turn_seq: int | None, prev_question: str | None, keep_text: bool = False
) -> Iterator[None]:
    """Scopes the fields above to one turn. The previous question is stored as a hash; its text only when `keep_text`
    (local debugging, SPP_CONSULTA_TRACE_REDACT=0): the same switch the v3 trace uses."""
    fields: dict[str, Any] = {
        "conversation_id": conversation_id,
        "turn_seq": turn_seq,
        "prev_question_hash": text_hash(prev_question),
    }
    if keep_text and prev_question:
        fields["prev_question"] = prev_question[:300]
    token = _TURN_LOG.set(fields)
    try:
        yield
    finally:
        _TURN_LOG.reset(token)


class SessionRecorder:
    """Records calls to the session file and the audit log; keeps the in-memory chart registry."""

    def __init__(
        self,
        session_file: Path | str | None = None,
        question_id: str | None = None,
        log_path: Path | None = None,
    ):
        sf = session_file or os.environ.get(ENV_SESSION_FILE)
        self.session_file = Path(sf) if sf else None
        self.question_id = question_id or os.environ.get(ENV_QUESTION_ID) or "-"
        self.log_path = log_path or LOG_PATH
        self.calls: list[dict[str, Any]] = []
        self.components: dict[str, dict[str, Any]] = {}

    def register_component(self, spec: dict[str, Any]) -> None:
        """UI components (chart | table | kpi | alert_list) built by the engine, addressable by id (ADR-0007)."""
        self.components[spec["id"]] = spec

    def record(self, tool: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        entry = {"seq": len(self.calls) + 1, "tool": tool, "args": args, "result": result}
        self.calls.append(entry)
        if self.session_file:
            self.session_file.parent.mkdir(parents=True, exist_ok=True)
            with self.session_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
        self._audit(tool, args, result)

    def _audit(self, tool: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            row = {
                "ts": datetime.now(UTC).isoformat(timespec="seconds"),
                "question_id": self.question_id,
                "tool": tool,
                "args": args,
                "result_hash": digest(result, 64),
                **turn_log_fields(),
            }
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass  # the audit log must never break an answer; the session file is the verification source


def read_session(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out
