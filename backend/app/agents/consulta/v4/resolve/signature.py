"""Delexicalised form and signature of a question (design §4.4): the key of the T1 plan-template cache and of the
example retrieval.

`delex` is the folded question with every mention replaced by its type: entities are NOT kept (a different client does
not change the plan, ⟨CLIENTE⟩ covers them all) but whatever changes the plan IS kept by its canonical key (a metric,
a named set, a vs base, a form, an output cue, an axis...). Numbers keep only their unit (⟨NUM:k$⟩).

`signature` is the sorted multiset of the tags plus the shape of the conversation state (no focus | focus with output X
and axes Y), so «¿y por cliente?» with and without a focus never share a template.

Two questions with the same `delex` + `signature` have the same `slots` (id, tag) sequence EXCEPT for the weak
mentions the reader may or may not detect in the same words; `slots` is therefore stored with every T1 entry and
compared on a hit, so a template is only ever applied to a mention table shaped exactly like the one it was verified
on (the plan refers to mention ids, which are positional in the question).

Pure function of the `MentionTable` (and the state shape): no catalog, no data.

TRACE: design 18 §4.4, §4.6; ADR-0038
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.agents.consulta.v4.ingress.normalize import fold_text
from app.agents.consulta.v4.resolve.mentions import Mention, MentionTable

NO_FOCUS = "sin_foco"
_DIM_TAGS = {
    "Sub-CG": "SUBCG",
    "Sub-Ind": "SUBIND",
    "Cluster": "CLUSTER",
    "MM-Cluster": "MMCLUSTER",
    "Master Client Level 1 Name": "CLIENTE",
}
_PUNCT = re.compile(r"[¿?¡!]")
_WS = re.compile(r"\s+")
_SLUG = re.compile(r"[^A-Z0-9]+")


@dataclass(frozen=True)
class Delexicalised:
    delex: str
    signature: str
    slots: tuple[tuple[str, str], ...]  # (mention / number / unknown id, tag), every one, in id order

    @property
    def slots_digest(self) -> str:
        return hashlib.sha256("|".join(f"{i}={t}" for i, t in self.slots).encode()).hexdigest()[:16]


def state_shape(focus_output: str | None = None, focus_axes: Sequence[str] = ()) -> str:
    """`sin_foco` | `foco:<output>:<axes sorted, + joined>`: the part of the state that changes how a short question reads."""
    if not focus_output:
        return NO_FOCUS
    return f"foco:{focus_output}:{'+'.join(sorted(focus_axes)) or '-'}"


def _slug(s: str) -> str:
    return _SLUG.sub("", s.upper()) or "X"


def tag_of(m: Mention) -> str:
    """The placeholder tag of a mention (reading chosen as the question would bind it: the default, else the first)."""
    r = (m.reading(m.default_reading) if m.default_reading else None) or m.first
    b = r.binding
    if m.weak:
        return "~"
    t = r.type
    if b.kind == "all":
        tag = "TODO"
    elif t == "client":
        tag = "CLIENTE"
    elif t == "dim_value":
        tag = _DIM_TAGS.get(b.dim or "", _slug(b.dim or "VALOR"))
    elif t == "block":
        tag = "BLOQUE"
    elif t == "set":
        tag = f"SET:{b.name}"
    elif t == "lens":
        tag = f"LENTE:{b.name}"
    elif t == "metric":
        tag = f"METRICA:{b.key}"
    elif t == "axis":
        tag = f"EJE:{b.dim or b.name or b.key}"
    elif t == "vs_cue":
        tag = f"VS:{b.key}"
    elif t == "form_cue":
        tag = f"FORMA:{b.key}"
    elif t == "output_cue":
        tag = f"SALIDA:{b.key}" + (f":{b.name}" if b.name else "")
    elif t == "ordinal":
        tag = f"ORD:{b.key}"
    elif t == "anaphora":
        tag = "VOLVER" if b.key == "back" else "ANAFORA"
    elif t == "time":
        tag = f"TIEMPO:{b.key}"
    elif t == "glossary":
        tag = f"GLOSARIO:{b.name}"
    elif t == "no_source_topic":
        tag = f"SINFUENTE:{b.name}"
    elif t == "refusal_cue":
        tag = "RECHAZO"
    elif t == "unknown_term":
        tag = "TERMINO"
    elif t == "severity":
        tag = f"SEV:{b.key}"
    else:
        tag = _slug(t)
    return tag + ("?" if m.ambiguous and not m.default_reading else "")


def delexicalise(table: MentionTable, state: str = NO_FOCUS) -> Delexicalised:
    """`delex`, `signature` and `slots` of a resolved question."""
    text = table.text
    folded = fold_text(text)
    spans: list[tuple[int, int, str]] = []  # (start, end, tag) of what gets replaced
    slots: list[tuple[str, str]] = []
    for m in table.mentions:
        tag = tag_of(m)
        slots.append((m.id, tag))
        if tag != "~":
            spans.append((m.span[0], m.span[1], tag))
    for n in table.numbers:
        # a claim's VALUE is part of the key: its caveat («Tu cifra… no coincide») is in the cached answer (T0)
        tag = f"CLAIM:{n.unit_hint}:{n.value:g}" if n.claim else f"NUM:{n.unit_hint}"
        slots.append((n.id, tag))
        spans.append((n.span[0], n.span[1], tag))
    for u in table.unknown:
        slots.append((u.id, "DESCONOCIDO"))
        spans.append((u.span[0], u.span[1], "DESCONOCIDO"))
    spans.sort()
    out: list[str] = []
    pos = 0
    for s, e, tag in spans:
        if s < pos:  # overlaps something already replaced: the earlier / longer one wins
            continue
        out.append(folded[pos:s])
        out.append(f" ⟨{tag}⟩ ")
        pos = e
    out.append(folded[pos:])
    delex = _WS.sub(" ", _PUNCT.sub(" ", "".join(out))).strip()
    tags = sorted(t for _, t in slots)
    return Delexicalised(delex, "|".join(tags) + f"#{state}", tuple(slots))
