"""es-ES figure formatting of the draft. The engine's k$ stays k$; prose writes M$ (k$ / 1000, same currency, K-073).

TRACE: REQ FR-15; K-073; non-negotiable 4
"""

from __future__ import annotations

from app.agents.diagnostico.engine import fmt_num

MINUS = "−"
M_THRESHOLD = 1000.0  # below 1.000 k$ the prose keeps k$ (0,3 M$ would hide the figure)


def short_money(k: float, signed: bool = False) -> str:
    """'68,5 M$' / '+1,6 M$' / '−940 k$'. Never mixes currencies: k$ -> M$ is the same dollar."""
    if abs(k) >= M_THRESHOLD or round(abs(k)) >= M_THRESHOLD:
        return f"{fmt_num(k / 1000, 1, signed)} M$"
    return f"{fmt_num(k, 0, signed)} k$"


def display_money(k: float, signed: bool = False) -> str:
    return f"{fmt_num(k, 2, signed)} k$"


def short_pct(pct: float, digits: int = 1, signed: bool = False) -> str:
    return f"{fmt_num(pct, digits, signed)} %"


def short_bps(bps: float) -> str:
    """Signed basis points: '−203 bps' / '+610 bps'."""
    return f"{fmt_num(bps, 0, True)} bps"


def short_ratio(x: float) -> str:
    return fmt_num(x, 2)


def join_es(items: list[str]) -> str:
    """'a', 'a y b', 'a, b y c'."""
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]
