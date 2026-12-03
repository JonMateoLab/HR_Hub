"""El perímetro: qué trozo de Iberia se está mirando. Es UNO para todo el portal (ADR-0050).

Hasta aquí cada pantalla tenía el suyo. El Resumen cortaba por país y Org Unit L3 —dos columnas del extracto—, Foco
acumulaba un nodo del árbol de organización más cinco filtros de detalle, y Explorar y Horas solo entendían el nodo.
Eran tres vocabularios para la misma idea: cambiar de sección perdía lo elegido, y «Digital Core» significaba una cosa
en el Resumen (``l3=``) y otra en Foco (``path=``), aunque las dos enseñaran las mismas personas.

El modelo vive aquí, una sola vez:

* ``path`` — un nodo del árbol, con su ruta completa («Digital Core > AI and Data»). Sustituye al ``l3`` del Resumen:
  un servicio es un nodo de profundidad 1, y el árbol baja más (hay L5 real en el extracto).
* los **filtros de detalle** —nivel, país, Management Level, Job Family Group e industria—, que se ACUMULAN sobre el
  nodo y nunca lo sustituyen.

Y con ellos, lo que se deduce del perímetro y antes se calculaba por separado en cada módulo: qué filas lo componen
(``apply``), si le aplica un objetivo OFICIAL (``scope_for``), cómo se nombra (``chips``, ``label``) y qué se puede
seguir eligiendo sin quedarse sin datos (``options``).

**Aquí no se calcula ninguna cifra**: esto solo elige filas. Las cifras siguen saliendo de ``kpis.aggregate`` +
``kpis.with_effective_goal``, igual que antes.

TRACE: spec §2.3, ADR-0050
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.cargable.ingest import value_rank
from app.cargable.repo import StoredLoad
from app.cargable.views import NO_DATA, SEP, UnknownNode, _split, hidden_units

# Los filtros que se acumulan sobre el nodo de organización, con el nombre que lleva cada uno en el portal.
DETAIL_FILTERS: dict[str, str] = {
    "level": "Management Level Group",
    "country": "País",
    "mgmt_level": "Management Level",
    "job_family": "Job Family Group",
    "industry": "Industria",
}


def normalize(details: dict[str, str | None] | None) -> dict[str, str | None]:
    """Las cinco claves siempre presentes, y el vacío siempre ``None`` (nunca `""`, que filtraría a cero filas)."""
    return {k: (details or {}).get(k) or None for k in DETAIL_FILTERS}


def check(path: str | None) -> None:
    """Una unidad que no se publica tampoco se alcanza escribiendo su ruta.

    La lista de ocultas servía para no LISTARLAS, pero el Resumen era el único que además comprobaba lo que le
    llegaba: en Foco, `?path=Commercial` entraba igual y la pantalla la enseñaba entera. Al vivir la guarda donde vive
    el perímetro, vale para todas las pantallas a la vez.

    El mensaje es el mismo que para un nodo inexistente, a propósito: así no se puede distinguir una unidad oculta de
    una que no existe.
    """
    partes = _split(path)
    if partes and partes[0] in hidden_units():
        raise UnknownNode("Ese nodo no existe en este corte")


def apply(fact: pd.DataFrame, path: str | None, details: dict[str, str | None]) -> tuple[str, pd.DataFrame]:
    """El perímetro: un nodo del árbol MÁS los filtros de detalle, todos a la vez.

    Devuelve la ruta normalizada y las filas hoja que caen dentro. El nodo incluye su SUBÁRBOL (el nodo y todo lo que
    cuelga de él), no solo las personas colgadas del nodo exacto.
    """
    check(path)
    prefix = SEP.join(_split(path))
    sub = fact
    if prefix:
        sub = sub[(sub["node_path"] == prefix) | sub["node_path"].str.startswith(prefix + SEP)]
    for key, value in details.items():
        if value is None:
            continue
        sub = sub[sub[key].isna()] if value == NO_DATA else sub[sub[key] == value]
    return prefix, sub


def scope_for(prefix: str, details: dict[str, str | None]) -> str:
    """Dónde puede aplicar un objetivo OFICIAL: solo la raíz sin filtros, o un servicio L3 sin filtros (spec §2.3).

    En cuanto se filtra por país, nivel o cualquier detalle, el objetivo oficial deja de existir para ese recorte y se
    usa el dinámico, marcado como estimación. No se inventa un objetivo oficial para un subconjunto.
    """
    if any(v is not None for v in details.values()):
        return "none"
    depth = len(_split(prefix))
    return "total" if depth == 0 else ("l3" if depth == 1 else "none")


def chips(prefix: str, details: dict[str, str | None]) -> list[dict[str, Any]]:
    """El perímetro dicho en piezas que se pueden quitar: primero el camino del árbol, después los detalles."""
    out: list[dict[str, Any]] = []
    parts = _split(prefix)
    for i, part in enumerate(parts):
        out.append(
            {
                "key": "path",
                "label": "Unidad" if i == 0 else f"Nivel {i + 3}",
                "value": part,
                "remove_to": SEP.join(parts[:i]),
            }
        )
    for key, label in DETAIL_FILTERS.items():
        if details.get(key) is not None:
            out.append({"key": key, "label": label, "value": details[key], "remove_to": None})
    return out


def label(prefix: str, details: dict[str, str | None]) -> str:
    """Cómo se nombra el perímetro en un título: las piezas elegidas, o «Iberia» si no hay ninguna."""
    piezas = [c["value"] for c in chips(prefix, details)]
    return " · ".join(piezas) if piezas else "Iberia"


def options(load: StoredLoad, period: str, path: str | None, details: dict[str, str | None]) -> dict[str, list[str]]:
    """Lo que el lateral puede ofrecer en cada filtro: los valores que SIGUEN existiendo con los demás puestos.

    Cada dimensión se calcula **sin su propio filtro**, para que elegir otro valor nunca lleve a un perímetro vacío.
    Los escalafones salen en su orden (``value_rank``); el resto, alfabético.
    """
    out: dict[str, list[str]] = {}
    for k in DETAIL_FILTERS:
        _, osub = apply(load.fact, path, {kk: vv for kk, vv in details.items() if kk != k})
        od = osub[osub["period_type"] == period]
        out[k] = sorted({str(v) for v in od[k].dropna().unique()}, key=lambda v, k=k: (value_rank(k, v), v))
    hidden = hidden_units()
    out["l3"] = sorted({str(v) for v in load.fact["l3"].dropna().unique()} - set(hidden))
    return out
