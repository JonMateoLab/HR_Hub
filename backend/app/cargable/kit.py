"""Building blocks of a Consulta answer (the shape the portal's Consulta page renders): facts, tables, and the answer envelope.

Shared by ``ask`` (the keyword intents) and ``explain`` (the structured questions) so both speak the same dialect.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from app.cargable.fmt import kusd, num, pct, pp

CATEGORY_NAMES = {
    "BD": "Business development (BD)",
    "MD&I": "Marketing, development and innovation (MD&I)",
    "M&O": "Management and operations (M&O)",
    "S&U": "Suspended and unassigned (S&U)",  # «Susp and Unassign» in the source
    "PD&R": "Professional development and recruiting (PD&R)",  # same names as the portal's CATEGORY_LABEL
}


def norm(s: str) -> str:
    """Lower-case ASCII (no accents), keeping symbols such as «&»."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def fact(value: float | None, unit: str, display: str) -> dict[str, Any]:
    """A figure the engine computed: ``display`` is the text to show."""
    return {"value": value, "unit": unit, "display": display}


def table(cid: str, title: str, rows: list[dict[str, Any]], total: dict[str, Any] | None = None, limit: int = 12) -> dict[str, Any]:
    """The standard table of a view row: chargeability, goal, gap, FTE and money impact."""
    cols = ["Chargeability", "Target", "vs target", "FTE", "Impact"]

    def vals(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "Chargeability": fact(r.get("chg"), "%", pct(r.get("chg"))),
            "Target": fact(r.get("goal"), "%", pct(r.get("goal"))),
            "vs target": fact(r.get("var_pp"), "pp", pp(r.get("var_pp"))),
            "FTE": fact(r.get("fte"), "FTE", num(r.get("fte") or 0, 0)),
            "Impact": fact(r.get("mon_var_kusd"), "$K", kusd(r.get("mon_var_kusd"))),
        }

    out = {
        "id": cid,
        "type": "table",
        "title": title,
        "columns": cols,
        "rows": [{"label": r["label"], "values": vals(r)} for r in rows[:limit]],
        "rows_total": len(rows),
    }
    if total:
        out["total"] = vals(total)
    return out


def step(label: str) -> dict[str, str]:
    return {"id": norm(label)[:24], "label": label, "question": label}


def result(
    *,
    md: str,
    understood: str,
    components: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    steps: list[str],
    outcome: str = "verified",
    clarify: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """The answer envelope. ``clarify`` are options the user can click (each one carries the full question to ask next)."""
    return {
        "conversation_id": None,
        "turn_id": "cargable",
        "answer_md": md,
        "verified": bool(components),
        "outcome": outcome,
        "understood": f"Understood: {understood}.",
        "assumptions": [],
        "components": components,
        "tool_calls": tools,
        "next_steps": [step(s) for s in steps],
        "alternatives": [],
        "clarify_options": clarify or [],
        "context_used": None,
        "error": None,
    }
