"""F12: a figure the user quotes as a premise («voy -16 % vs plan», «son 80 M$») is checked, never consumed.

`BoundTurn.claims` carries it (value as written, unit as written). The verifier compares it with the facts the answer
shows, in the same unit family, and when none agrees it adds a caveat that quotes the engine's figures (their `display`
text, the only way a figure may be quoted): «Tu cifra (-16 %) no coincide con la del motor (-7,27 %).» It never fails
the answer: the real figure was computed and verified, the user's one is the thing being corrected.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §4.3; TRIAGE F12; ADR-0038
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

# user unit -> (fact units it can be compared with, scale to the fact's display unit)
_FAMILY: dict[str, tuple[frozenset[str], float]] = {
    "%": (frozenset({"%", "pp"}), 1.0),
    "pp": (frozenset({"pp", "%"}), 1.0),
    "k$": (frozenset({"k$"}), 1.0),
    "M$": (frozenset({"k$"}), 1000.0),
    "k€": (frozenset({"k€"}), 1.0),
    "M€": (frozenset({"k€"}), 1000.0),
}
REL_TOL = 0.01  # a claim within 1 % of a shown figure agrees with it (display rounding)
ABS_TOL = 0.05  # and within 0,05 of the unit for small figures (a % shown to 2 decimals)


def claim_caveats(claims: Sequence[Any], facts: Iterable[Any]) -> tuple[str, ...]:
    """One caveat per claim no shown fact agrees with; none for a claim in a unit the engine does not show."""
    shown = [f for f in facts if getattr(f, "value", None) is not None]
    out: list[str] = []
    for c in claims:
        fam = _FAMILY.get(c.unit or "")
        if fam is None:
            continue
        units, scale = fam
        same = [f for f in shown if f.unit in units]
        if not same:
            continue
        want = c.value * scale
        if any(abs(f.value - want) <= max(REL_TOL * abs(want), ABS_TOL) for f in same):
            continue
        out.append(
            f"Tu cifra ({c.text}) no coincide con la del motor ({', '.join(f.display for f in same[:1])})."
        )
    return tuple(dict.fromkeys(out))
