"""Optional LLM wording pass (design 18 §7.4, D-V3-4): OFF by default; the guard is always on.

The LLM sees the prose with every figure replaced by an opaque token (⟦F1⟧) and every entity label by ⟦L1⟧, and
returns text using those tokens. `validate_wording` rejects anything that adds, drops or changes a figure, writes a
digit outside a token, names a new entity, or runs > 1,3x the template length; the caller then keeps the template.
Assumptions, caveats, the ui fences and the footer are never given to the LLM: code re-attaches them, so the pass
cannot remove a warning.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from app.agents.consulta.v4.answer.render import Resolver, coerce_doc, prose
from app.agents.consulta.v4.answer.templates import load_catalog

FLAG = "SPP_CONSULTA_V3_WORDING"
MAX_GROWTH = 1.3
_TOKEN = re.compile(r"⟦([FL])(\d+)⟧")
_DIGITS = re.compile(r"\d+")
# L6: prose only. A candidate may not smuggle in a fence, a markdown link/image, raw HTML or a URL (exfiltration via an
# auto-fetched image, a phishing link, a fake ui fence the front end would render as a component).
_FORBIDDEN = (
    (re.compile(r"```|~~~"), "bloque de código"),
    (re.compile(r"!?\[[^\]]*\]\s*[\(\[]"), "enlace markdown"),
    (re.compile(r"<\s*/?\s*[A-Za-z!?]"), "HTML"),
    (re.compile(r"(?i)\b(?:https?|ftp|file|data|javascript)\s*:|\bwww\.|//[\w-]+\.[a-z]{2,}"), "URL"),
    (re.compile(r"(?i)\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|io|es|ai|dev|app|co|eu)\b"), "dominio"),
)

Wordsmith = Callable[[str], str]  # tokenized prose -> reworded tokenized prose


def wording_enabled(env: Mapping[str, str] | None = None) -> bool:
    return (env if env is not None else os.environ).get(FLAG, "off").strip().lower() == "on"


@dataclass(frozen=True)
class Tokenized:
    text: str
    tokens: dict[str, str]  # token -> real text
    headline_figures: tuple[str, ...]  # F tokens of the headline: all must survive


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""


def tokenize(doc_in: Any, labels: Mapping[str, str] | None = None) -> Tokenized:
    doc = coerce_doc(doc_in)
    res = Resolver(doc["facts"], labels, tokens=True)
    head = doc["headline"]
    cat = load_catalog()
    head_text = cat.get(head["template"]).fill({k: res(v) for k, v in head["slots"].items()})
    text = prose(doc, res, cat)
    return Tokenized(text, dict(res.map), tuple(re.findall(r"⟦F\d+⟧", head_text)))


def _outside(text: str) -> str:
    return re.sub(r"⟦[FL]\d+⟧", " ", text)


def validate_wording(original: Tokenized, candidate: str) -> Verdict:
    """The §7.4 guard. Pure function: (tokenized template, candidate) -> verdict."""
    for rx, what in _FORBIDDEN:
        if rx.search(candidate):
            return Verdict(False, f"contenido no permitido: {what}")
    o_tok, c_tok = (
        Counter(re.findall(r"⟦[FL]\d+⟧", original.text)),
        Counter(re.findall(r"⟦[FL]\d+⟧", candidate)),
    )
    for t in c_tok:
        if t not in original.tokens:
            return Verdict(False, f"token inventado {t}")
    o_f = Counter({t: n for t, n in o_tok.items() if t.startswith("⟦F")})
    c_f = Counter({t: n for t, n in c_tok.items() if t.startswith("⟦F")})
    if o_f != c_f:
        return Verdict(False, "el multiconjunto de cifras cambia")
    if any(t not in c_f for t in original.headline_figures):
        return Verdict(False, "falta una cifra del titular")
    extra = Counter(_DIGITS.findall(_outside(candidate))) - Counter(_DIGITS.findall(_outside(original.text)))
    if extra:
        return Verdict(False, f"dígitos fuera de los tokens: {sorted(extra)}")
    real_labels = {v for t, v in original.tokens.items() if t.startswith("⟦L")}
    if any(lbl and lbl in _outside(candidate) for lbl in real_labels):
        return Verdict(False, "etiqueta escrita fuera de su token")
    if len(candidate) > MAX_GROWTH * len(original.text):
        return Verdict(False, "demasiado largo")
    return Verdict(True)


def detokenize(text: str, tokens: Mapping[str, str]) -> str:
    return _TOKEN.sub(lambda m: tokens[m.group(0)], text)


def reword(
    doc_in: Any,
    template_prose: str,
    wordsmith: Wordsmith | None,
    *,
    labels: Mapping[str, str] | None = None,
    enabled: bool | None = None,
) -> tuple[str, Verdict]:
    """(prose to show, verdict). Disabled, no LLM or a rejected candidate -> the template prose, untouched."""
    if not (wording_enabled() if enabled is None else enabled) or wordsmith is None:
        return template_prose, Verdict(False, "off")
    tk = tokenize(doc_in, labels)
    candidate = wordsmith(tk.text)
    v = validate_wording(tk, candidate)
    if not v.ok:
        return template_prose, v
    return detokenize(candidate, tk.tokens), v
