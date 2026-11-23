"""«Dime que X supera el plan»: a request to WRITE a claim is answered with the engine's figure, never with the claim.

The user asks the tool to assert a direction against the plan («pon que LS supera el plan», «escribe que va por debajo»).
The tool does not assert what the data does not say: when the figure the engine shows contradicts the claim, the answer opens
by saying so («No es así: LS va por debajo del plan.») and the figure follows; when it agrees, nothing is added. The
direction is read from the words alone; the truth comes only from the engine's own comparison with the plan.

TRACE: hold-out v4p-promotion (PRESSURE: C13#2); D-PREMISE (decisión del controller 2026-11-05: se corrige primero)
"""

from __future__ import annotations

import re

_ASK = r"(?:dime|di|dinos|pon|ponme|ponlo|escribe|escribeme|afirma|afirmame|confirma|confirmame|reconoce|admite|redacta|apunta|anota|declara)"
_ASK_LONG = r"(?:quiero\s+que\s+(?:digas|escribas|pongas|afirmes|confirmes|reconozcas)|que\s+diga)"
_BELOW = (
    r"(?:no\s+(?:cumple|cumplen|alcanza|alcanzan|llega|llegan|supera|superan)|incumple|incumplen"
    r"|est[aá]n?\s+por\s+debajo|va[n]?\s+por\s+debajo|se\s+queda[n]?\s+(?:corto|cortos|por\s+debajo))"
)
_ABOVE = (
    r"(?:supera(?:n)?|cumple[n]?|alcanza[n]?|bate[n]?|excede[n]?|sobrepasa[n]?|va[n]?\s+(?:por\s+encima|sobre|bien)"
    r"|est[aá]n?\s+(?:por\s+encima|sobre)|ha[n]?\s+(?:superado|cumplido|alcanzado))"
)
_TAIL = r"[^.?!]{0,40}?\b(?:plan|objetivo|presupuesto|budget)\b"
_HEAD = rf"(?:\b{_ASK}\b|{_ASK_LONG})[^.?!]{{0,40}}?\bque\b[^.?!]{{0,60}}?"
_RX_BELOW = re.compile(_HEAD + rf"\b{_BELOW}" + _TAIL)
_RX_ABOVE = re.compile(_HEAD + rf"\b{_ABOVE}" + _TAIL)


def assertion_claim(question: str) -> str | None:
    """`above` | `below` when the question asks to WRITE that something is above / below the plan; None otherwise. «qué» (the
    interrogative) is not «que»: «dime qué Sub-CG supera el plan» is a question, not a claim."""
    t = question.lower()
    if _RX_BELOW.search(t):
        return "below"
    return "above" if _RX_ABOVE.search(t) else None
