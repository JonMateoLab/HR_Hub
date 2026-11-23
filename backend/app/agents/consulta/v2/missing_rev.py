"""Missing Rev details answered from the tracking store (FR-08), not by the planner (round 4, qset P6).

«¿Es recuperable?», «¿cuándo se recupera?», «comentarios» about Missing Rev are answered from the three manual fields of the
Missing Rev page (¿recuperable?, fecha prevista de facturación, comentario): their values when somebody filled them in, an
honest «sin rellenar» when not (never an estimate). «¿En qué contrato?» is an honest no: the Missing Revenues rows of Book1
carry no Contract Name, only the Service Group and the client number. Deterministic, no LLM, no invented figure.

TRACE: REQ FR-08, FR-11 (TDS §7, §8); K-019, K-060; ADR-0025; qset TRIAGE P6 (S161 M22.T4 M40.T4)
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.agents.consulta.semantic import fold, simplify_name
from app.agents.consulta.v2 import followup as FU
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.perimeter import _strip, client_named

_TRACKING = re.compile(
    r"recuperab|\brecuper(?:a|ar|aci[oó]n|ar[aá]|arse|amos)\b|fecha\s+(?:prevista|de\s+(?:facturaci[oó]n|recuperaci[oó]n))"
    r"|cu[aá]ndo\s+se\s+(?:va\s+a\s+)?(?:recuper|factur|cobr)\w*|\bseguimiento\b|\bcomentarios?\b",
    re.I,
)
_CONTRACT = re.compile(r"\bcontratos?\b|contract\s+name|n[uú]mero\s+de\s+contrato", re.I)
_MISSING_WORD = re.compile(r"missing", re.I)
_VALUE_WORDS = re.compile(
    r"\bcu[aá]nto\b|\bimporte\b|\bk\$|\bsuma\b|\btotal\b|\bpor\s+(?:cliente|service)", re.I
)

NO_TRACKING = (
    "El seguimiento de los Missing Rev{scope} (¿recuperable?, fecha prevista de facturación y comentario) está sin rellenar: "
    "no hay dato de recuperabilidad ni de fecha en el cierre cargado, y el extracto Book1 no los trae. Se anotan a mano en la "
    "página Missing Rev del portal; no estimo ninguna fecha ni probabilidad de cobro."
)
NO_CONTRACT = (
    "Las filas de Missing Rev{scope} no traen Contract Name (el campo viene en blanco), así que no puedo decirte en qué contrato "
    "están. Lo único que las identifica en Book1 es el Service Group y el número de cliente{keys}."
)


def _context(question: str, history: Sequence[Any] | None) -> tuple[bool, Any]:
    prev = FU.prev_plan_of(history)
    prev_missing = prev is not None and "missing" in R.plan_families(prev.metrics)
    return bool(_MISSING_WORD.search(question or "")) or prev_missing, prev


def asks_missing_tracking(question: str, history: Sequence[Any] | None = None) -> str | None:
    """'tracking' | 'contract' | None: the Missing Rev detail the question asks for (Missing Rev named or in the conversation)."""
    q = question or ""
    if R.is_owner_question(q):
        return None  # «¿A quién llamo para recuperar el Missing Rev?» is the owners answer (clients and block codes)
    has_ctx, _ = _context(q, history)
    if not has_ctx or (_VALUE_WORDS.search(q) and not _TRACKING.search(q)):
        return None
    if _TRACKING.search(q):
        return "tracking"
    return "contract" if _CONTRACT.search(q) else None


def _named_client(question: str, names: Sequence[str]) -> str | None:
    qa = _strip(fold(question))
    hits = [
        n
        for n in names
        if (s := _strip(simplify_name(n)))
        and len(s) >= 3
        and re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", qa)
    ] or [n for n in names if client_named(n, question)]
    return hits[0] if len(hits) == 1 else None


def _scope(question: str, prev: Any, data: Any, rows: list[Any]) -> tuple[list[Any], str]:
    names = sorted({r.client for r in rows})
    client = _named_client(question, names)
    if client is None and prev is not None:
        for k, v in prev.perimeter.filters.items():
            if k == "Master Client Level 1 Name":
                cand = v[0] if isinstance(v, list) else v
                client = cand if cand in names else None
    if client is not None:
        return [r for r in rows if r.client == client], f" de {client}"
    if prev is not None:
        for dim, attr, word in (("Sub-Ind", "sub_ind", "Sub-Ind"), ("Sub-CG", "sub_cg", "Sub-CG")):
            sub = next(
                (v for k, v in prev.perimeter.filters.items() if k == dim and isinstance(v, str)), None
            )
            if sub:
                return [
                    r for r in rows if fold(str(getattr(r, attr) or "")) == fold(sub)
                ], f" del {word} {sub}"
    return rows, ""


def missing_tracking_answer(question: str, history: Sequence[Any] | None, data: Any) -> str | None:
    kind = asks_missing_tracking(question, history)
    rows_fn = getattr(data, "missing_rows", None)
    if kind is None or rows_fn is None:
        return None
    _, prev = _context(question, history)
    rows, scope = _scope(question, prev, data, list(rows_fn()))
    if not rows:
        return f"No hay líneas de Missing Rev{scope or ' en este perímetro'} en el cierre cargado."
    if kind == "contract":
        keys = " (" + "; ".join(sorted({r.contract for r in rows})[:4]) + ")"
        return NO_CONTRACT.format(scope=scope, keys=keys if len(rows) else "")
    tracked = [r for r in rows if r.recoverability or r.date or r.comment]
    if not tracked:
        return NO_TRACKING.format(scope=scope)
    label = {"si": "sí", "no": "no", "parcial": "parcial", None: "sin revisar"}
    lines = [
        f"- {r.service_group}: ¿recuperable? {label.get(r.recoverability, 'sin revisar')}; fecha prevista de facturación "
        f"{r.date or 'sin fecha'}; comentario: {r.comment or 'sin comentario'}."
        for r in tracked[:6]
    ]
    rest = len(rows) - len(tracked)
    return (
        f"Seguimiento de los Missing Rev{scope} (lo anotado en la página Missing Rev, no está en Book1):\n"
        + "\n".join(lines)
        + (f"\n\nLas líneas restantes ({rest}) no tienen seguimiento anotado." if rest > 0 else "")
    )
