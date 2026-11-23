"""«Cola larga» / long tail: a concept the catalog defines, never a word to drop (hold-out COLALARGA, ISSUE-095).

`config/params.yaml::long_tail_k` (k$, Mid Market's lens): a long-tail client is one with Revenue BELOW that parameter. The
question is rewritten BEFORE it is read, so the whole pipeline works on an explicit criterion with its threshold («clientes
con menos de 100 k$ de revenue»): the planner has a number to consume, the verifier checks the condition against it
(VC-03 threshold fidelity) and the answer states where the number comes from. Pure text: no I/O here (the caller reads the
parameter).

TRACE: config/params.yaml long_tail_k (ADR-0027); hold-out v4p-promotion (COLALARGA: S067, S117, C12-1)
"""

from __future__ import annotations

import re

_RX = re.compile(
    r"(?<!\w)(?:(?P<art>los|las|el|la)\s+)?"
    r"(?:(?P<noun>clientes?|cuentas?)\s+(?:de\s+|en\s+)?(?:(?:la|el)\s+)?)?"
    r"cola\s+larga(?!\w)",
    re.IGNORECASE,
)


def _es(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def read_long_tail(text: str, threshold_k: float) -> tuple[str, str] | None:
    """(the question with «cola larga» made explicit, the sentence that states the definition), or None when the question
    does not say «cola larga»."""
    m = _RX.search(text)
    if m is None:
        return None
    crit = f"con menos de {threshold_k:g} k$ de revenue"
    noun = m.group("noun")
    art = m.group("art")
    repl = f"{art + ' ' if art else ''}{noun} {crit}" if noun else f"los clientes {crit}"
    note = f"Cola larga: clientes con menos de {_es(threshold_k)} k$ de Revenue (umbral de la cola larga de Mid Market)."
    return text[: m.start()] + repl + text[m.end():], note
