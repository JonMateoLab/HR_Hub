"""Mi panel: guardar una vista y volver a ella sabiendo SOBRE QUÉ CORTE está calculada.

Una tarjeta nunca guarda una cifra, solo la definición (ADR-0042): al pintarla se vuelve a calcular con el mismo motor
que el resto del portal. Eso evita el fallo clásico del Excel guardado, que enseña cifras viejas con aspecto de nuevas.

De ahí sale la decisión que gobierna este módulo, ``cut_mode``:

* ``pinned``  — siempre el corte sobre el que se guardó. Es **el resultado de esa quincena**, y no se mueve.
* ``latest``  — se recalcula sobre el corte más reciente. Es **una pregunta viva**, y la respuesta dice sobre qué corte
  está hecha y si ese corte ya no es el de cuando se guardó (``moved``).

Las dos cosas son útiles y se confunden con facilidad, así que la tarjeta dice siempre cuál es.

Si una tarjeta no se puede recalcular (la unidad ya no existe en el corte nuevo, el corte fijado se ha borrado), vuelve
``stale`` con el motivo y **sin cifras**: nunca un número de otro perímetro.

TRACE: spec §2.3, §5
"""

from __future__ import annotations

import json
import os
from typing import Any

from app.cargable import ask as ask_mod
from app.cargable import focus as focus_mod
from app.cargable.panel_store import CargablePanelStore, PanelError, StoredCard
from app.cargable.repo import CargableRepository, RepositoryError
from app.cargable.understand import Scope
from app.cargable.views import UnknownNode

DEFAULT_OWNER = "local"

FOCUS_KEYS = ("path", "level", "country", "mgmt_level", "job_family", "industry")


def owner_of(header_user: str | None = None) -> str:
    """Quién es el dueño de las tarjetas.

    **Esto es un espacio de nombres, no un permiso.** El portal es local y de solo lectura, y no hay autenticación: si
    alguien dice ser otro, lo es. Separar las tarjetas por dueño desde el principio es lo que permitirá, el día que haya
    identidad de verdad (``app/api/identity.py`` del asset original, deny-by-default), conectar una cosa con otra sin
    rehacer los datos. Mientras tanto no protege nada y no debe presentarse como si lo hiciera.
    """
    return (header_user or os.environ.get("CARGABLE_USER") or DEFAULT_OWNER).strip() or DEFAULT_OWNER


# ----------------------------------------------------------------------------------------------- definiciones
def _focus_definition(raw: dict[str, Any]) -> dict[str, Any]:
    d = {k: (str(raw.get(k) or "").strip() or None) for k in FOCUS_KEYS}
    by = str(raw.get("by") or "org")
    if by not in focus_mod.BREAKDOWNS:
        raise PanelError(422, f"Desglose no válido: {by}")
    return {**d, "by": by}


def _consulta_definition(raw: dict[str, Any]) -> dict[str, Any]:
    question = " ".join(str(raw.get("question") or "").split())
    if not question:
        raise PanelError(422, "La tarjeta de consulta necesita una pregunta.")
    if len(question) > 4000:
        raise PanelError(422, "La pregunta es demasiado larga.")
    scope = Scope.from_dict(raw.get("scope"))
    return {"question": question, "scope": scope.as_dict() if scope else None}


def build_definition(kind: str, raw: dict[str, Any]) -> dict[str, Any]:
    if kind == "focus":
        return _focus_definition(raw)
    if kind == "consulta":
        return _consulta_definition(raw)
    raise PanelError(422, f"Tipo de tarjeta no válido: {kind}")


def default_title(kind: str, definition: dict[str, Any]) -> str:
    if kind == "consulta":
        return definition["question"]
    active = [definition[k] for k in FOCUS_KEYS if definition.get(k)]
    where = " · ".join(active) if active else "Total Iberia"
    return f"{where} por {focus_mod.BREAKDOWNS[definition['by']].lower()}"


def dedupe_key(kind: str, definition: dict[str, Any], period: str, cut_mode: str, saved_as_of: str) -> str:
    """Dos tarjetas son la misma si piden lo mismo del mismo modo. Un corte fijado distinto es OTRA tarjeta."""
    stamp = saved_as_of if cut_mode == "pinned" else "latest"
    return json.dumps([kind, definition, period, cut_mode, stamp], ensure_ascii=False, sort_keys=True)


# ------------------------------------------------------------------------------------------------- recalcular
def _stale(card: StoredCard, reason: str, as_of: str | None = None) -> dict[str, Any]:
    return {
        **card.as_dict(),
        "stale": True,
        "reason": reason,
        "as_of_used": as_of,
        "moved": False,
        "payload": None,
    }


def render(repo: CargableRepository, card: StoredCard) -> dict[str, Any]:
    """La tarjeta, recalculada ahora. Nunca devuelve una cifra guardada."""
    wanted = card.saved_as_of if card.cut_mode == "pinned" else None
    try:
        load = repo.get(None, wanted)
    except RepositoryError:
        if card.cut_mode == "pinned":
            return _stale(card, f"El corte del {card.saved_as_of} ya no está cargado en el motor.", card.saved_as_of)
        return _stale(card, "No hay ningún corte cargado en el motor.")

    as_of = (load.manifest.get("as_of") or [None])[0]
    # una tarjeta viva mirada sobre un corte posterior al que se guardó: hay que DECIRLO, no enseñar la cifra a secas
    moved = bool(card.cut_mode == "latest" and as_of and as_of != card.saved_as_of)

    try:
        if card.kind == "focus":
            d = card.definition
            payload = focus_mod.focus(
                load,
                card.period,
                d.get("path"),
                d.get("by", "org"),
                {k: d.get(k) for k in FOCUS_KEYS if k != "path"},
            )
        else:
            d = card.definition
            payload = ask_mod.answer(d["question"], load, card.period, repo, context=d.get("scope"))
    except UnknownNode:
        where = " · ".join(str(card.definition[k]) for k in FOCUS_KEYS if card.definition.get(k)) or "el perímetro"
        return _stale(card, f"«{where}» no tiene filas en el corte del {as_of}. ¿Se ha reorganizado la unidad?", as_of)
    except (KeyError, ValueError):  # una definición vieja que ya no encaja no debe tumbar el panel entero
        return _stale(card, f"Esta tarjeta no se ha podido recalcular sobre el corte del {as_of}.", as_of)

    return {
        **card.as_dict(),
        "stale": False,
        "reason": None,
        "as_of_used": as_of,
        "moved": moved,
        "payload": payload,
    }


# ------------------------------------------------------------------------------------------------- operaciones
def list_cards(repo: CargableRepository, store: CargablePanelStore, owner: str, *, with_payload: bool = False) -> dict[str, Any]:
    cards = store.list(owner)
    if with_payload:
        return {"owner": owner, "cards": [render(repo, c) for c in cards]}
    return {"owner": owner, "cards": [c.as_dict() for c in cards]}


def add_card(
    repo: CargableRepository,
    store: CargablePanelStore,
    owner: str,
    *,
    kind: str,
    raw_definition: dict[str, Any],
    period: str,
    cut_mode: str,
    as_of: str | None,
    title: str | None,
) -> dict[str, Any]:
    definition = build_definition(kind, raw_definition)
    try:
        load = repo.get(None, as_of)
    except RepositoryError as e:
        raise PanelError(404, str(e)) from e
    saved_as_of = (load.manifest.get("as_of") or [""])[0]
    card, created = store.add(
        owner,
        kind,
        title or default_title(kind, definition),
        definition,
        period=period,
        cut_mode=cut_mode,
        saved_as_of=saved_as_of,
        dedupe_key=dedupe_key(kind, definition, period, cut_mode, saved_as_of),
    )
    return {"card": card.as_dict(), "created": created}
