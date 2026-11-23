"""S7 (actionable ambiguity note) and S8 (correction acknowledgement): data for the controls the answer shows.

Both are deterministic and carry labels, never figures. S7 only exists where the engine left STRUCTURED meta:
- v2: the plan (its Sub-CG filter and metric) and the fact that the engine appended the ambiguity note (the note is
  recognised by its fixed lead-in, its figure is never read);
- v3: the `assumptions` list, whose «Leo «X» como A; en B sería otra cifra.» and «Leído como A; también existe el B.» lines name
  the alternative readings.
Anything else stays a text note.

S8 adds no engine logic: a question that opens as a correction AND whose `context_used.changed` is not empty gets
`correction = {replaced: [{label, was}], kept: [label]}` so the answer can say «Corregido: …».

TRACE: CONVERSATION-UX-REVIEW §3.4, §3.5 (S7, S8)
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.consulta.semantic import fold

COUNTRY = "Country/Location"
_V2_NOTE = re.compile(r"como Sub-CG; por país \(Country/ ?Location\) sería")
_V3_NOTE = re.compile(r"^Leo «(?P<a>.+?)» como (?P<b>.+?); en (?P<c>.+?) sería otra cifra\.?$")
_CORRECTION = re.compile(
    r"^\s*(?:no\b[\s,.:;!-]*|me\s+refer[ií]a\b|quer[ií]a\s+decir\b|quise\s+decir\b|mejor\b|en\s+vez\s+de\b|en\s+lugar\s+de\b|corrijo\b)",
    re.I,
)
# D-AMBIG 2: «Leído como Sub-CG A&D; también existe el Sub-Ind A&D.» / «…también existen el X, el Y y el Z.»
_V4_NOTE = re.compile(r"^Leído como (?P<used>.+?); también existen? el (?P<rest>.+?)\.?$")
_V4_SPLIT = re.compile(r", el | y el ")
MAX_ALTERNATIVES = 3


def _title(v: str) -> str:
    return v.title() if v.isupper() else v


def _measure_of(items: list[dict]) -> str | None:
    ms = [i["label"] for i in items if i.get("kind") == "measure"]
    return ms[0] if len(ms) == 1 else None


def v2_alternatives(plan: dict | None, answer_md: str) -> list[dict[str, str]]:
    """«Ver Portugal por país (Country/Location)»: only when the v2 note is in the answer and the plan has a Sub-CG value."""
    if not isinstance(plan, dict) or not _V2_NOTE.search(answer_md or ""):
        return []
    filters = (plan.get("perimeter") or {}).get("filters") or {}
    sub = next(
        (v for k, v in filters.items() if fold(k).replace(" ", "-") == "sub-cg" and isinstance(v, str)), None
    )
    if not sub:
        return []
    metrics = plan.get("metrics") or []
    what = str(metrics[0]) if metrics else "Lo mismo"
    name = _title(sub)
    return [
        {
            "label": f"Ver {name} por país ({COUNTRY})",
            "question": f"{what} de {name} como país ({COUNTRY}), no como Sub-CG",
        }
    ]


def v3_alternatives(assumptions: list[str] | None, items: list[dict]) -> list[dict[str, str]]:
    """One button per other reading a note declares: «Leo «X» como A; en B sería otra cifra.» (re-ask X read as B) or D-AMBIG 2's
    «Leído como Sub-CG A&D; también existe el Sub-Ind A&D.» (re-ask with the other reading's dimension word and value)."""
    what = _measure_of(items) or "Lo mismo"
    out: list[dict[str, str]] = []
    for a in assumptions or []:
        m = _V3_NOTE.match(a.strip())
        if m:
            x, other = m.group("a"), m.group("c")
            out.append({"label": f"Ver {x} como {other}", "question": f"{what} de {x} como {other}"})
            continue
        d = _V4_NOTE.match(a.strip())  # the usual reading answered; each other reading is «<dimension> <value>»
        for part in _V4_SPLIT.split(d.group("rest")) if d else ():
            out.append({"label": f"Ver el {part}", "question": f"{what} de {part}"})
    return out[:MAX_ALTERNATIVES]


def is_correction(question: str) -> bool:
    return bool(_CORRECTION.match(question or ""))


def correction(question: str, context_used: dict | None) -> dict[str, Any] | None:
    """`{replaced: [{label, was?}], kept: [label]}` when the question opens as a correction and the engine changed something."""
    if not context_used or not is_correction(question):
        return None
    changed = context_used.get("changed") or []
    if not changed:
        return None
    replaced = [{"label": c["label"], **({"was": c["was"]} if c.get("was") else {})} for c in changed]
    return {"replaced": replaced, "kept": [i["label"] for i in context_used.get("inherited") or []]}
