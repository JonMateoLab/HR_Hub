"""«¿Con qué umbral salta la alerta de Revenue vs plan?»: the rule book (config/alerts.yaml, the effective one with the
overrides of /config) is the source, never the data and never «sin fuente» (qset S142: the package «no trae un umbral»
while the rule sits in the YAML). The answer is the rule's own thresholds, bands and minimum, flagged provisional (D5).
No planner, no writer: nothing for an LLM to invent.

TRACE: REQ FR-09, FR-11 (TDS §6, §7); ADR-0025; D5; qset round 5 (S142)
"""

from __future__ import annotations

import re

from app.agents.consulta.semantic import fold
from app.agents.consulta.v2 import rules as R
from app.agents.diagnostico.rules import Rule, load_rulebook

_ASKS = re.compile(
    r"\bumbral(?:es)?\b|\bthresholds?\b|(?:cu[aá]ndo|con\s+qu[eé]|a\s+partir\s+de\s+qu[eé]|desde\s+qu[eé]|a\s+qu[eé]\s+nivel)\b[^?]{0,50}\b(?:salta|saltan|se\s+dispara|se\s+activa|se\s+genera|avisa|alerta)",
    re.I,
)
_ALERT = re.compile(r"alerta|aviso|regla", re.I)
_DATA_ASK = re.compile(
    r"\b(?:qu[eé]|cu[aá]les|cu[aá]ntas|dame|lista\w*)\s+(?:\w+\s+){0,2}(?:alertas|avisos)\b.*\b(?:umbral|supera|por\s+encima|por\s+debajo)\b",
    re.I,
)
_BY_FAMILY = {
    "revenue": ("rev-vs-plan",),
    "sales": ("sales-vs-plan",),
    "margin": ("cci-vs-plan", "cci-vs-lfy"),
    "missing": ("missing-rev",),
}


_LFY_ALERT = re.compile(
    r"\balertas?\b[^?]{0,40}\b(?:cci|margen)\b[^?]{0,30}\b(?:a[ñn]o\s+(?:pasado|anterior)|lfy|vs\.?\s*py)\b|\b(?:cci|margen)\b[^?]{0,30}\b(?:a[ñn]o\s+(?:pasado|anterior)|lfy)\b[^?]{0,30}\balertas?\b",
    re.I,
)


def asks_threshold(question: str) -> bool:
    """A threshold question, or «¿hay alguna alerta de CCI% vs año pasado?»: that rule exists but is DISABLED (no validated threshold),
    which is the answer (qset S147)."""
    q = question or ""
    return (bool(_ASKS.search(q) and _ALERT.search(q)) and not _DATA_ASK.search(q)) or bool(
        _LFY_ALERT.search(q)
    )


def _pct(x: float) -> str:
    return f"{x * 100:.0f}".replace("-", "−") + " %"


def _fmt(rule: Rule, x: float) -> str:
    if rule.metric.endswith("_pct"):
        return _pct(x)
    if rule.metric.endswith("_pp"):
        return f"{x * 100:.0f}".replace("-", "−") + " pp"
    return f"{x:,.0f}".replace(",", ".") + " k$"


def _sentence(rule: Rule, provisional: bool) -> str:
    th, bands = rule.threshold, rule.severity_bands
    if rule.threshold.bound is None:
        off = "La regla está desactivada: " if not rule.enabled else ""
        return f"«{rule.name}»: sin umbral definido. {off}{rule.disabled_reason or 'sin umbral validado'}; no se inventa uno, así que no hay alertas de esta regla."
    below = th.direction == "lt"
    parts = [
        f"«{rule.name}» salta cuando el valor queda {'por debajo de' if below else 'por encima de'} {_fmt(rule, th.bound)} (REVISAR)"
    ]
    if bands.alerta is not None:
        parts[0] += f" y pasa a ALERTA {'por debajo de' if below else 'desde'} {_fmt(rule, bands.alerta)}"
    if rule.min_abs:
        parts.append(f"solo cuenta si la desviación supera {_fmt_k(rule.min_abs)} (mínimo anti-ruido)")
    if not rule.enabled:
        parts.append(f"la regla está desactivada: {rule.disabled_reason}")
    text = "; ".join(parts) + "."
    return text + (" Umbral provisional (D5), pendiente de validación por negocio." if provisional else "")


def _fmt_k(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".") + " k$"


def threshold_answer(question: str) -> str | None:
    if not asks_threshold(question):
        return None
    book = load_rulebook()
    fam = R.question_families(question)
    ids: list[str] = []
    for f in ("revenue", "sales", "margin", "missing"):
        if f in fam:
            ids += list(_BY_FAMILY[f])
    if re.search(r"peque[ñn]as?\s+cuentas|sin\s+realizar|unmapped", fold(question)):
        ids.append("unmapped")
    rules = [r for r in book.rules if r.id in ids]
    if "margin" in fam and not re.search(r"lfy|a[ñn]o\s+(?:pasado|anterior)", question, re.I):
        rules = [r for r in rules if r.enabled]
    elif "margin" in fam:
        rules = [r for r in rules if r.id == "cci-vs-lfy"]
    if not rules:
        rules = book.active()
    return "\n\n".join(_sentence(r, r.status != "active") for r in rules)
