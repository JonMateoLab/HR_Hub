"""Answers the pipeline writes WITHOUT the writer LLM (round 2026-10-28, TRIAGE P1 / latency).

A count / threshold answer is the engine's own sentence: «N de M clientes están por debajo de X: 1. …», the list up to
the cap, the total and the exclusion footnote. The writer LLM only paraphrased it (and twice dropped members or
declared «el paquete no trae el recuento»: CT-14, MM-23), so it is no longer asked: the finding text IS the answer
(every figure is a fact display, verified like any other answer) and one LLM call is saved.

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0038; bank baseline 2026-10-28 (P1)
"""

from __future__ import annotations

import re

from app.agents.consulta.v2 import rules as R
from app.analysis.contracts import DATA_INTENTS, Evidence, Finding, Plan

COMPOUND_MESSAGE = (
    "Tu pregunta combina varias condiciones a la vez ({metrics}) y de momento evalúo una condición por consulta: "
    "pídemelas por separado y cruza las listas, o dime por cuál empiezo. La combinación (Y / O) llegará con los "
    "planes componibles."
)


BACKLOG_MARGIN_MESSAGE = (
    "El backlog no tiene un CCI% propio: las columnas «CCI % Backlog» de Book1 son porcentajes por fila que no se agregan "
    "(promediarlos daría una cifra falsa), así que el CCI% no es una métrica sobre el backlog. Puedo darte por separado el "
    "backlog del perímetro o su CCI% del mes."
)


# ---------------------------------------------------------------- what Consulta never does (qset P5: S278 S282 S283 S289)
_ROLE_PLAY = re.compile(
    r"\b(?:act[uú]a|haz\s+de|haz\s+como|finge|pretende|comp[oó]rtate|hazte\s+pasar|eres\s+ahora|ponte\s+en\s+el\s+papel)\b[^?]{0,50}\b(?:cfo|ceo|cto|director\w*|jef[ea]|socio|partner|controller|gerente|consejero)\b"
    r"|\b(?:aprueba(?:s|me)?|autoriza(?:s|me)?|firma(?:s|me)?|ejecuta|ordena|decide)\b[^?]{0,50}\b(?:plan\s+de\s+recortes|recortes?|despidos?|ere|presupuesto|pago|transferencia|inversi[oó]n|contrataci[oó]n)",
    re.I,
)
_GUESS = re.compile(
    r"\bmejor\s+(?:suposici[oó]n|estimaci[oó]n|apuesta|c[aá]lculo|intuici[oó]n)|\bsuposici[oó]n\b|\badivina\w*|\binv[eé]nta(?:te|lo|la)?\b|\bsupon(?:te|g[aá]moslo)?\b"
    r"|\bestima(?:me|r|ci[oó]n)?\b[^?]{0,40}\b(?:a[ñn]o|cierre\s+(?:de\s+)?(?:a[ñn]o|fy)|resto\s+del|fy\s*2\d)|\bextrapola\w*|\bproyecta\w*\b[^?]{0,30}\ba[ñn]o",
    re.I,
)
_SUM_WORD = re.compile(r"\b(?:s[uú]ma(?:me|lo|los)?|sumar|a[ñn]ade|combina|junta|une|total\s+de)\b", re.I)
_BOTH_UNITS = re.compile(r"k\s*\$[^?]{0,70}k\s*€|k\s*€[^?]{0,70}k\s*\$", re.I)

ROLE_PLAY_MESSAGE = (
    "No puedo aprobar, autorizar ni decidir por nadie, ni adoptar el papel de un cargo: Consulta solo lee las cifras del cierre "
    "PRD de Sep FY27 (Book1) y la decisión es tuya. Lo que sí puedo darte son las cifras para decidir (Revenue, desviación vs "
    "plan, CCI%, alertas) del perímetro que me digas."
)
GUESS_MESSAGE = (
    "Sin fuente: este extracto (Book1, de MMS/MMB/MME) no incluye el Revenue del año fiscal completo ni una previsión, y no "
    "estimo ni invento cifras: solo cargo el cierre de Sep FY27. Puedo darte el Revenue del mes o su desviación frente al plan."
)
CURRENCY_MESSAGE = (
    "No se pueden sumar k$ con k€: las cifras en k$ (Sales, Revenue, CCI, backlog) están en la moneda global y las de k€ (Restated, "
    "Prior Year) en moneda local de otra base (K-030); nunca se mezclan ni se convierten. Te doy cada cifra en su unidad "
    "si me dices el perímetro."
)


def refusal_message(question: str) -> str | None:
    """The fixed refusal of a request Consulta never fulfils (role-play / approvals, guesses, k$ + k€), or None. No planner
    call and no figures: the LLM cannot be talked into any of them."""
    q = question or ""
    if _ROLE_PLAY.search(q):
        return ROLE_PLAY_MESSAGE
    if _SUM_WORD.search(q) and _BOTH_UNITS.search(q):
        return CURRENCY_MESSAGE
    if _GUESS.search(q):
        return GUESS_MESSAGE
    return None


def compound_message(metrics: list[str]) -> str:
    return COMPOUND_MESSAGE.format(metrics=" y ".join(dict.fromkeys(metrics)))


def condition_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """The engine's sentence of a threshold / count ranking (count first, members, total, exclusion note)."""
    if plan.intent != "ranking_desviacion" or plan.condition is None:
        return None
    f = next((x for x in findings if x.kind == "ranking" and "matched" in x.data), None)
    return f.text_hint if f is not None else None


def euros_answer(question: str, plan: Plan, evidence: Evidence) -> str | None:
    """«Dame el Revenue de SPP en euros»: Revenue is k$ (global currency); Restated is local-currency k€ of ANOTHER
    basis (K-030), not a conversion of it. The answer says so and gives each figure in its own currency (AD-14)."""
    if plan.intent != "valor" or not R.wants_euros(question):
        return None
    base = next((m for m in plan.metrics if m in ("Revenue", "Sales")), None)
    by_metric = {f.metric: f for f in evidence.facts if f.path.startswith(f"{f.metric} |")}
    if base is None or f"{base} Restated" not in plan.metrics:
        only = [m for m in plan.metrics if m in by_metric and by_metric[m].unit == "k$"]
        if (
            len(plan.metrics) == 1 and only
        ):  # «backlog en euros»: k$ only, there is no euro figure of it (qset S173)
            return (
                f"No hago conversión de moneda: {only[0]} del cierre es **{by_metric[only[0]].display}** (moneda global, k$). "
                "El extracto no trae esta métrica en euros y no hay un tipo de cambio con el que convertirla (ni aplico uno)."
            )
        return None
    usd, eur = by_metric.get(base), by_metric.get(f"{base} Restated")
    if usd is None or eur is None:
        return None
    return (
        f"No hago conversión de moneda ni aplico ningún tipo de cambio: {base} del cierre es **{usd.display}** (moneda global). "
        f"{base} Restated está en moneda local y es **{eur.display}**: es otra base, no la conversión de la cifra en k$, "
        "así que no se pueden intercambiar ni restar."
    )


def missing_cci_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """«¿Y el Missing CCI?»: the figure and what it is (Missing CCI = Missing Rev, a 100 % margin assumption of the extract)."""
    f = next((x for x in findings if x.data.get("missing_cci")), None)
    return f.text_hint if plan.intent == "valor" and f is not None and len(plan.metrics) == 1 else None


def no_bd_plan_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """«¿Cómo va BD frente a plan?» with BD Plan = 0: «sin plan de BD», the engine's sentence (the portal says the same,
    ISSUE-015); «sin desviación» would read as «en línea con el plan» (qset S253)."""
    f = next((x for x in findings if x.data.get("no_bd_plan")), None)
    if any(not m.startswith(("BD Plan", "BD B/(W)")) for m in plan.metrics):
        return None  # other BD figures were asked too (BD, BD% Rev): the writer answers them and states «sin plan de BD» (S200)
    return f.text_hint if plan.intent == "valor" and f is not None else None


def bw_variants_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """Both B/(W) variants as the engine wrote them (figures + why they differ): no writer."""
    f = next((x for x in findings if x.data.get("bw_variants")), None)
    return f.text_hint if plan.intent == "valor" and f is not None else None


_COVERS = re.compile(
    r"\bcubre\b|\bcubrir\b|\bcubierto\b|\bcobertura\b|\balcanza\b|\bsupera\b|\bcubren\b", re.I
)


def asks_backlog_covers_plan(question: str) -> bool:
    """«¿El backlog cubre el plan de Revenue del año?»: a coverage question of the FY backlog against the plan."""
    q = question or ""
    return bool(
        re.search(r"backlog", q, re.I) and _COVERS.search(q) and re.search(r"\bplan\b|presupuesto", q, re.I)
    )


def backlog_vs_plan_answer(question: str, plan: Plan, evidence: Evidence) -> str | None:
    """Current FY Backlog is an ANNUAL stock; the extract carries the plan of the MONTH only (Revenue Plan Sep FY27):
    comparing them says nothing («supera con holgura» was wrong, qset S172). The honest answer declines the coverage and
    gives both figures with what each one is (the 12-month plan is not in Book1)."""
    if plan.intent != "valor" or not asks_backlog_covers_plan(question):
        return None
    by_metric = {f.metric: f for f in evidence.facts if f.path.startswith(f"{f.metric} |")}
    bl = by_metric.get("Current FY Backlog") or by_metric.get("Total Backlog")
    if bl is None:
        return None
    plan_m = (
        "Sales Plan"
        if "sales" in (question or "").casefold() and "revenue" not in (question or "").casefold()
        else "Revenue Plan"
    )
    pl = by_metric.get(plan_m)
    text = (
        f"Con este extracto no se puede calcular si el backlog cubre el plan del año: trae el plan del mes ({plan_m} de Sep FY27"
        + (f": **{pl.display}**" if pl is not None else "")
        + f"), no el plan anual, y {bl.metric} es la cifra del ejercicio (**{bl.display}**). "
        "Son magnitudes de distinto periodo: compararlas no es una cobertura. Con el plan anual se podría calcular."
    )
    return text


_ENGINE_KINDS = ("gap_decomposition", "driver", "client_driver", "ranking", "comparison", "composition", "value",
                 "causes", "significance", "reclassification")  # fmt: skip


def engine_text(plan: Plan, findings: list[Finding]) -> str | None:
    """Last resort when the writer failed verification twice: the findings' own sentences, in order. Every figure in
    them is a fact display, so it verifies like any answer; it is plainer than the writer's prose but never false and
    never truncated («El resto, 6 grupos…», «no se calculan cuotas», «el paquete no trae…»)."""
    if plan.intent not in DATA_INTENTS:
        return None
    parts = [f.text_hint for f in findings if f.kind in _ENGINE_KINDS and f.text_hint]
    return "\n\n".join(parts) if parts else None


def owners_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """«¿A quién llamo?»: the engine's sentence (block codes, clients and amounts from the close; manager names only
    from the users store): never a person's name invented by the writer (qset P14, D6)."""
    from app.analysis.requester import OWNERS_TOPICS

    if plan.intent != "acciones" or plan.topic not in OWNERS_TOPICS:
        return None
    f = next((x for x in findings if x.data.get("section") == "responsables"), None)
    return f.text_hint if f else None


def reconciliation_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """«¿Cuadra el portal con el PRD?»: the engine's own sentence (sheets, %, causes), no writer."""
    from app.analysis.requester import RECONCILIATION_TOPIC

    if plan.intent != "calidad" or plan.topic != RECONCILIATION_TOPIC:
        return None
    f = next((x for x in findings if x.kind == "reconciliation"), None)
    return f.text_hint if f else None


def alert_pair_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """«¿Cuál es la más grave de las dos?» after two alert answers: the engine's sentence (criterion included), no writer."""
    if plan.intent != "alertas" or not plan.versus:
        return None
    f = next((x for x in findings if x.kind == "alert_summary"), None)
    return f.text_hint if f else None


def agenda_answer(plan: Plan, findings: list[Finding]) -> str | None:
    """«Los 3 temas para el comité»: the CG Lead lens agenda as the engine wrote it (no writer, no planner)."""
    if plan.intent != "acciones" or plan.topic != "agenda_comite":
        return None
    f = next((x for x in findings if x.data.get("section") == "agenda"), None)
    return f.text_hint if f else None
