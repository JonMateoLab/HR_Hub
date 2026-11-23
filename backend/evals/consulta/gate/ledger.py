"""The hold-out spend ledger (DS-REVIEW F11): an append-only table with one row per run of a sealed set.

The sealed sets (qset2 hold-out, qset3) are single-use evidence: every look at them costs some of their blindness. The ledger makes
each look visible. `record_spend` only ever appends; nothing in the gate rewrites or deletes a row, and the runner refuses a sealed
run without a reason (`--reason`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

LEDGER_NAME = "SPEND-LEDGER.md"
MIN_REASON_CHARS = 8
HEADER = """# Sealed-set spend ledger

Append-only: one row per run of a sealed set (qset2 hold-out, qset3). Written by `python -m evals.consulta.gate` before the run
starts; never edit or delete a row (a correction is a new row). Local only.

| date (UTC) | label | set | git sha | engine | reason |
|---|---|---|---|---|---|
"""


def ledger_path(root: Path) -> Path:
    return root / LEDGER_NAME


def require_reason(reason: str | None) -> str:
    """A sealed run needs a human reason, not an empty flag."""
    r = " ".join((reason or "").split())
    if len(r) < MIN_REASON_CHARS:
        raise ValueError(
            f"a sealed-set run needs --reason (at least {MIN_REASON_CHARS} characters): why is this spend worth it?"
        )
    return r


def record_spend(
    root: Path, label: str, set_name: str, git_sha: str, engine: str, reason: str, resume: bool = False
) -> str:
    """Appends one row and returns it. `resume` marks a re-invocation of a label that already has records for the set."""
    reason = require_reason(reason).replace("|", "/")
    p = ledger_path(root)
    root.mkdir(parents=True, exist_ok=True)
    new = not p.exists() or p.stat().st_size == 0
    row = (
        f"| {datetime.now(UTC).strftime('%Y-%m-%d %H:%M')} | {label} | {set_name} | {git_sha} | {engine} | "
        f"{reason}{' (resume)' if resume else ''} |"
    )
    with p.open("a", encoding="utf-8") as f:
        if new:
            f.write(HEADER)
        f.write(row + "\n")
    return row


def read_rows(root: Path) -> list[list[str]]:
    p = ledger_path(root)
    if not p.exists():
        return []
    rows = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        if ln.startswith("| ") and not ln.startswith("| date") and set(ln) - set("|- "):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
    return rows
