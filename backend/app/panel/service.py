"""Mi panel: pin validation and RECOMPUTE of a card on the current close (ADR-0042).

Consulta card: the stored executed plan is re-validated (QV, bound level) and re-run through the same build -> verify
-> render path as a clicked clarification option (`V3Engine.replay`): NO translator, NO LLM. Lens card: the lens page is
rebuilt with its filters and the one section is picked. A card that cannot be recomputed is `stale` with an honest
reason and NO figures; stored figures do not exist, so none can ever be shown stale.

TRACE: ADR-0042; non-negotiables 1, 2 (every figure from the engine; the LLM never computes)
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.agents.consulta.v4.pipeline import PlanInvalid, V3Engine
from app.agents.consulta.v4.state.model import DATA_OUTPUTS, ConversationState, shown_step
from app.api import filters as F
from app.api import lens_filters as LF
from app.api import lenses as L
from app.api.state import AppState
from app.consulta.store import Turn
from app.lenses import BadBlock, build_page
from app.panel.models import CardRender, HowItWasComputed, PinConsulta, PinLens
from app.panel.store import PanelError, StoredCard

OK = ("verified", "verified_with_assumption")
STALE_PREFIX = "Esta tarjeta ya no se puede recalcular"
PIN_TYPES = ("chart", "table", "kpi")
GLOBAL_LABELS = {
    "country": "País", "dimension": "Dimensión", "group": "Service Group", "period": "Periodo", "gbucket": "G Bucket",
}  # fmt: skip


TOOL_LABELS = {"visualizer": "Motor de Consulta", "table": "Motor de Consulta", "kpi": "Motor de Consulta"}
TITLE_MAX = 120
FOLLOW_UP_WORDS = 5  # a question with fewer words than this is a follow-up that means nothing on its own


def _digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


# ------------------------------------------------------------------------------------------------ pin
def pin_formats(outcome: str | None, verified: bool, components: list[dict] | None, state: dict | None) -> list[str] | None:
    """What the portal may offer under «Añadir a mi panel» for an answer: the component types it can keep drawing
    (a subset of chart / table / kpi), or None when the answer cannot be pinned (not verified, no stored plan)."""
    if outcome not in OK or not verified or not state:
        return None
    try:
        _plan_of_state(state)
    except PanelError:
        return None
    kinds = [t for t in PIN_TYPES if any(c.get("type") == t for c in components or [])]
    return kinds or None


def default_consulta_title(turn: Any) -> str:
    """Default title of a pinned Consulta turn: the question, unless it is a short follow-up («¿Y por bloque?») that
    says nothing on its own; then the «He entendido» text the engine stored for the turn (prefix and full stop dropped)."""
    question = (turn.question or "").strip()
    title = question
    if len(question.split()) < FOLLOW_UP_WORDS:
        understood = ((getattr(turn, "view", None) or {}).get("understood") or "").strip()
        understood = re.sub(r"^He entendido:\s*", "", understood).rstrip(" .")
        if understood:
            title = understood
    if len(title) > TITLE_MAX:
        title = title[: TITLE_MAX - 1].rstrip() + "…"
    return title


def _stored_plan(turn: Turn) -> dict[str, Any]:
    return _plan_of_state(turn.state)


def _plan_of_state(state: dict | None) -> dict[str, Any]:
    """The EXECUTED plan of the turn (the one whose figures were shown), from its stored conversation state."""
    st = ConversationState.from_json(state)
    if st is None:
        raise PanelError(422, "Esta respuesta no guarda su plan, así que no se puede fijar.")
    for focus in (st.meta_focus, st.focus):  # a headline answer is the meta focus of its turn
        if focus is not None and focus.turn_seq == st.turn_seq:
            if shown_step(focus.query).output in DATA_OUTPUTS or focus is st.meta_focus:
                return focus.query.model_dump(mode="json")
    raise PanelError(422, "Esta respuesta no se puede fijar: no tiene un plan de datos que recalcular.")


def consulta_definition(engine: V3Engine, turn: Turn, body: PinConsulta) -> tuple[dict, dict, str, str]:
    """(source, definition, default title, dedupe key) of a pinned turn; refuses what cannot be recomputed."""
    if turn.outcome not in OK or not turn.verified:
        raise PanelError(422, "Solo se pueden fijar respuestas verificadas con cifras.")
    comps = [c for c in (turn.components or turn.charts or []) if c.get("type") in PIN_TYPES]
    if not comps:
        raise PanelError(422, "Esta respuesta no tiene gráfico ni tabla que fijar.")
    if body.format != "all" and not any(c.get("type") == body.format for c in comps):
        raise PanelError(422, f"Esta respuesta no tiene {body.format} que fijar.")
    plan = _stored_plan(turn)
    if errors := engine.check_plan(plan):  # validate on pin too: never pin what cannot be recomputed
        raise PanelError(422, f"Esta respuesta no se puede fijar: {errors[0].message_es}")
    st = ConversationState.from_json(turn.state)
    view = st.presentation if st is not None else "auto"  # ADR-0043: a pinned pie stays a pie
    definition = {
        "plan": plan,
        "presentation": {"format": body.format, "components": [c.get("type") for c in comps], "view": view},
        "question": turn.question,
    }
    source = {"conversation_id": body.conversation_id, "turn_id": body.turn_id, "question": turn.question}
    key = ["consulta", plan, body.format, *([view] if view != "auto" else [])]  # the same plan as a pie is another card
    return source, definition, default_consulta_title(turn), _digest(key)


def lens_definition(state: AppState, body: PinLens) -> tuple[dict, dict, str, str]:
    if body.lens not in L.load_lenses():
        raise PanelError(404, f"Lente desconocida: {body.lens}")
    bad = sorted(set(body.filters) - set(F.FILTER_KEYS))
    if bad:
        raise PanelError(422, f"Filtros desconocidos: {', '.join(bad)}")
    lf = F.pick_lens_filters(body.lens, body.lens_filters)
    if set(lf) != set(body.lens_filters):
        raise PanelError(
            422, f"Filtros de lente no válidos para {body.lens}: {sorted(set(body.lens_filters) - set(lf))}"
        )
    page = _lens_page(state, body.lens, body.filters, lf)  # raises PanelError when it does not build
    sec = _pick_section(page, body.section_id)
    if sec is None:
        raise PanelError(422, f"La lente {body.lens} no tiene la sección «{body.section_id}».")
    definition = {"lens": body.lens, "filters": dict(body.filters), "lens_filters": lf, "section_id": sec.id}
    label = L.load_lenses()[body.lens].label
    return (
        {"lens": body.lens, "lens_label": label}, definition, lens_default_title(label, definition, sec),
        _digest(["lens", definition]),
    )  # fmt: skip


def filter_words(definition: dict[str, Any]) -> list[str]:
    """The lens and global filters of a card as «Sub-CG LS» / «País Spain» (lens filters first)."""
    specs = {s.key: s.label for s in F.lens_specs(definition.get("lens", ""))}
    out = [f"{specs.get(k, k)} {v}" for k, v in (definition.get("lens_filters") or {}).items()]
    out += [f"{GLOBAL_LABELS.get(k, k)} {v}" for k, v in (definition.get("filters") or {}).items()]
    return out


def lens_default_title(label: str, definition: dict[str, Any], sec: Any) -> str:
    words = filter_words(definition)
    if words and words[0].startswith(f"{label} "):  # Responsable: «Responsable JC», not «Responsable · Responsable JC»
        base = ", ".join(words)
    else:
        base = f"{label} · {', '.join(words) or 'Total SPP'}"
    return base if sec.kind == "headline" else f"{base} · {sec.title}"


_UNKNOWN_VALUE = re.compile(r"^(?P<filter>.+): valor desconocido '(?P<value>.*)' en (?P<lens>.+)$")


def _gone(message: str, lens_label: str) -> str:
    """A pin-time validation message turned into what a card says when it can no longer be recomputed."""
    if m := _UNKNOWN_VALUE.match(message):
        return f"el filtro {m['filter']} = {m['value']} ya no existe en la lente {lens_label}"
    return message[:1].lower() + message[1:].rstrip(".")


def _lens_page(state: AppState, lens: str, filters: dict[str, str], lf: dict[str, str], *, stale: bool = False):
    try:
        LF.validate(state, lens, lf, filters)
        return build_page(state, lens, filters, None, lf)
    except (F.FilterError, BadBlock, LookupError, KeyError) as e:
        msg = str(e.args[0]) if e.args else str(e)
        if stale:
            msg = _gone(msg, L.load_lenses()[lens].label)
        raise PanelError(422, msg) from e


def _pick_section(page, section_id: str | None):
    if section_id is None:
        return next(
            (s for s in page.sections if s.kind == "headline"), page.sections[0] if page.sections else None
        )
    return next((s for s in page.sections if s.id == section_id), None)


# ------------------------------------------------------------------------------------------------ render
def source_line(card: StoredCard) -> str:
    d = card.definition
    if card.kind == "consulta":
        return f"De tu pregunta: «{d.get('question', '')}»"
    lens = card.source.get("lens_label") or d.get("lens")
    parts = [f"Lente {lens}"]
    specs = {s.key: s.label for s in F.lens_specs(d.get("lens", ""))}
    for k, v in (d.get("lens_filters") or {}).items():
        parts.append(f"{specs.get(k, k)} = {v}")
    for k, v in (d.get("filters") or {}).items():
        parts.append(f"{GLOBAL_LABELS.get(k, k)} = {v}")
    return " · ".join(parts)


def _stale(card: StoredCard, period: str | None, why: str) -> CardRender:
    return CardRender(
        id=card.id, kind=card.kind, title=card.title, status="stale", source_line=source_line(card), period=period,
        error=f"{STALE_PREFIX}: {why}",
    )  # fmt: skip


_QV_MISSING = re.compile(r"^La (?P<what>[^«]+?) «(?P<name>[^»]*)» no existe en el catálogo\.?$")


def _plain_qv(message: str) -> str:
    """«La medida «Foo» no existe en el catálogo.» -> «la medida «Foo» ya no existe» (no catalogue jargon)."""
    if m := _QV_MISSING.match(message):
        return f"la {m['what']} «{m['name']}» ya no existe"
    return message[:1].lower() + message[1:].rstrip(".")


def _how_from_components(res: Any, comps: list[dict[str, Any]], load_id: str | None) -> HowItWasComputed:
    perimeter, measures, sources, rows = [], [], [], 0
    for c in comps:
        if c.get("subtitle") and c["subtitle"] not in perimeter:
            perimeter.append(c["subtitle"])
        for col in c.get("columns") or []:
            if col.get("label") and col["label"] not in measures:
                measures.append(col["label"])
        if c.get("type") == "kpi" and c.get("label") and c["label"] not in measures:
            measures.append(c["label"])
        if c.get("type") == "chart":
            for ser in c.get("series") or []:
                if ser.get("name") and ser["name"] not in measures:
                    measures.append(ser["name"])
            rows = max(rows, max((len(ser.get("points") or []) for ser in c.get("series") or []), default=0))
        if c.get("type") == "table":
            rows = max(rows, int(c.get("rows_total") or len(c.get("rows") or [])))
        src = TOOL_LABELS.get((c.get("source") or {}).get("tool") or "", "Motor de Consulta")
        if (c.get("source") or {}).get("tool") and src not in sources:
            sources.append(src)
    return HowItWasComputed(
        understood=res.meta.get("understood"), assumptions=list(res.meta.get("assumptions") or []),
        perimeter=perimeter, measures=measures, rows=rows or None, sources=sources,
        tool_calls=[c for c in res.tool_calls if not str(c.get("tool", "")).startswith("v2.")], load_id=load_id,
    )  # fmt: skip


def render_consulta(engine: V3Engine, card: StoredCard, period: str | None) -> CardRender:
    d = card.definition
    try:
        view = (d.get("presentation") or {}).get("view")  # ADR-0043: a pinned pie replays as a pie
        res = engine.replay(d["plan"], presentation=view) if view and view != "auto" else engine.replay(d["plan"])
    except PlanInvalid as e:
        return _stale(card, period, _plain_qv(e.errors[0].message_es) if e.errors else "el plan ya no es válido")
    except Exception as e:  # noqa: BLE001  one broken card never breaks the panel
        return _stale(card, period, f"el motor falló al recalcularla ({type(e).__name__})")
    outcome = res.meta.get("outcome")
    if outcome not in OK:
        return _stale(
            card, period, "el verificador del motor ya no da por buena esta consulta con el cierre actual"
        )
    fmt = (d.get("presentation") or {}).get("format", "all")
    comps = [c for c in res.components if c.get("type") in PIN_TYPES]
    shown = [c for c in comps if fmt == "all" or c.get("type") == fmt] or comps
    if not shown:
        return _stale(card, period, "la consulta ya no devuelve gráfico ni tabla")
    load_id = res.meta.get("versions", {}).get("load_id") or engine.lexicon().load_id
    return CardRender(
        id=card.id, kind="consulta", title=card.title, status="ok", source_line=source_line(card), period=period,
        components=shown, how=_how_from_components(res, shown, load_id),
    )  # fmt: skip


def _measure_line(k: dict[str, Any]) -> str | None:
    """«Revenue (k$)»: a headline measure with its unit, exactly as the lens page shows it (never invented)."""
    label = k.get("label") or k.get("key")
    if not label:
        return None
    unit = ((k.get("value") or {}).get("unit") or "").strip()
    return f"{label} ({unit})" if unit else str(label)


def lens_how(card: StoredCard, sec: Any, notes: list[str], period: str | None, load_id: str | None) -> HowItWasComputed:
    """«Cómo se calculó» of a lens card, from the section the lens page already built."""
    d = card.definition
    label = card.source.get("lens_label") or L.load_lenses()[d["lens"]].label
    data = sec.data if isinstance(sec.data, dict) else {}
    measures = [m for k in data.get("kpis") or [] if (m := _measure_line(k))]
    if not measures:
        measures = [m for c in data.get("columns") or [] if (m := _measure_line(c))]
    perimeter = [f"Perímetro: {_perimeter_words(d)}"]
    if period:
        perimeter.append(f"Cierre: {period}")
    section = "cabecera" if sec.kind == "headline" else sec.title
    return HowItWasComputed(
        understood=sec.subtitle, perimeter=perimeter, measures=measures, notes=notes,
        sources=[f"Lente {label} · {section}"], load_id=load_id,
    )  # fmt: skip


def _perimeter_words(d: dict[str, Any]) -> str:
    specs = {s.key: s.label for s in F.lens_specs(d.get("lens", ""))}
    parts = [f"{specs.get(k, k)} = {v}" for k, v in (d.get("lens_filters") or {}).items()]
    parts += [f"{GLOBAL_LABELS.get(k, k)} = {v}" for k, v in (d.get("filters") or {}).items()]
    return ", ".join(parts) or "todo el cierre (sin filtros)"


def render_lens(state: AppState, card: StoredCard, period: str | None) -> CardRender:
    d = card.definition
    try:
        if d["lens"] not in L.load_lenses():
            return _stale(card, period, f"la lente «{d['lens']}» ya no existe")
        page = _lens_page(state, d["lens"], d.get("filters") or {}, d.get("lens_filters") or {}, stale=True)
    except PanelError as e:
        return _stale(card, period, e.message)
    sec = _pick_section(page, d.get("section_id"))
    if sec is None:
        return _stale(card, period, f"la sección «{d.get('section_id')}» ya no existe en esta lente")
    prov = sec.provenance
    notes = [
        x
        for x in (sec.data.get("rule"), sec.data.get("legend"), sec.data.get("note"), sec.data.get("basis"))
        if isinstance(x, str)
    ]
    how = lens_how(card, sec, notes, period, prov.load_id if prov else None)
    payload = {
        "layout": page.layout, "title": page.title, "cards": [c.model_dump(mode="json") for c in page.cards] if sec.kind == "headline" else [],
        "section": sec.model_dump(mode="json"), "provisional": page.provisional,
        "reclassified_nodes": page.reclassified_nodes, "lens_filters": page.lens_filters,
    }  # fmt: skip
    return CardRender(
        id=card.id, kind="lens", title=card.title, status="ok", source_line=source_line(card), period=period,
        lens=payload, how=how,
    )  # fmt: skip


def render_card(state: AppState, engine: V3Engine | None, card: StoredCard) -> CardRender:
    try:
        period = state.current().period_label
    except LookupError:
        return _stale(card, None, "todavía no hay ningún cierre cargado")
    if card.kind == "lens":
        return render_lens(state, card, period)
    if engine is None:
        return _stale(card, period, "el motor de Consulta no está disponible")
    return render_consulta(engine, card, period)
