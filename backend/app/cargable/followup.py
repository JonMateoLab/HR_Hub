"""Repreguntas: reconocer que una pregunta CONTINÚA la anterior, y negarse en claro cuando no hay contexto.

El fallo que esto corrige es el peor de los posibles en una reunión. Antes, «solo España» después de preguntar por
Digital Core caía en las reglas por palabras clave y contestaba con el ranking de países de **toda Iberia**, sin decir
en ningún momento que había perdido el hilo. Una respuesta plausible y equivocada es peor que un «no sé».

La Consulta sigue siendo **sin estado**: el contexto no se guarda en el servidor, viaja en la petición. El portal manda
dos cosas, las dos opcionales:

* ``context``  — el perímetro que el usuario tiene en pantalla (los filtros de Foco);
* ``previous`` — el ámbito que usó la respuesta anterior (la API lo devuelve en ``scope_used``).

Reglas, en este orden:

1. Si la pregunta NO parece una continuación, se responde como siempre (nada cambia para las preguntas completas).
2. Si lo parece y hay contexto, se **estrecha** el ámbito heredado con lo que nombre la pregunta nueva, y la respuesta
   dice qué ha heredado.
3. Si lo parece y NO hay contexto, se dice **eso mismo** y se ofrece la pregunta completa. Nunca se contesta otra cosa.

TRACE: spec §5
"""

from __future__ import annotations

import re
from dataclasses import replace

from app.cargable.kit import norm
from app.cargable.repo import StoredLoad
from app.cargable.understand import Reading, Scope, dimension_of, intent_of, read_scope

# Marcas explícitas de continuación. Solo marcas explícitas: adivinar por longitud o por falta de verbo convertiría
# preguntas completas en repreguntas y rompería lo que hoy funciona.
MARKERS: list[tuple[str, str]] = [
    ("narrow", r"^\W*(solo|solamente|unicamente|nada mas)\b"),
    ("narrow", r"^\W*(dentro de (ahi|eso|ella|el)|de (esos|esas|ellos|ellas|ahi)|ahi dentro)\b"),
    ("add", r"^\W*y\b(?!\s*(que|cual|como|cuanto|donde|por que)\b)"),
    ("add", r"^\W*(ahora|entonces|pues)\b"),
    ("add", r"^\W*(tambien|ademas)\b"),
    ("refer", r"\b(ese|esa|eso|esos|esas|aquel|aquella|el mismo|la misma|esta unidad|ese servicio|ese nivel|ese pais)\b"),
    ("refer", r"\b(el|la) (primer[oa]?|segund[oa]|tercer[oa]|ultim[oa])\b"),
    ("refer", r"\bde (la|el) (anterior|de antes)\b|\bla anterior\b"),
]

# Continuaciones que esta Consulta no sabe hacer todavía, y que hay que reconocer para decirlo en concreto en vez de
# soltar el mensaje genérico de «no sé».
UNSUPPORTED: list[tuple[str, str]] = [
    (r"\borden(a|alo|arlo|ar|ado)\b|\bordename\b|\bde mayor a menor\b|\bde menor a mayor\b", "ordenar la tabla"),
    (r"\b(el|la) (primer[oa]?|segund[oa]|tercer[oa]|ultim[oa])\b", "referirme a una fila por su posición"),
    (r"\bexport|\bdescarg|\bexcel\b|\bcsv\b", "exportar"),
    (r"\bgrafic|\bchart\b", "dibujar un gráfico"),
]


def kinds(question: str) -> set[str]:
    """Qué tipo de continuación es. La distinción decide si se puede responder sin contexto:

    * ``narrow`` («solo España», «dentro de eso») y ``refer`` («ese nivel», «la segunda») **estrechan o señalan** algo
      anterior: sin saber qué era, la pregunta no tiene sentido. Hay que negarse.
    * ``add`` («y por país», «ahora por nivel») solo **añade un corte**: lo que se pide está completo y el perímetro
      implícito es todo Iberia, que la respuesta nombra. Se puede responder.
    """
    qn = norm(question)
    return {kind for kind, pat in MARKERS if re.search(pat, qn)}


def is_followup(question: str) -> bool:
    """¿La pregunta se apoya en la anterior? Solo por marcas explícitas."""
    return bool(kinds(question))


def needs_context(question: str) -> bool:
    """¿Es de las que NO se pueden responder sin saber de qué iba la anterior?"""
    return bool(kinds(question) & {"narrow", "refer"})


def unsupported_reason(question: str) -> str | None:
    """Qué pide una continuación que esta Consulta aún no sabe hacer, para poder decirlo con nombre."""
    qn = norm(question)
    return next((what for pat, what in UNSUPPORTED if re.search(pat, qn)), None)


def inherit(named: Scope | None, base: Scope) -> tuple[Scope, list[str]]:
    """El ámbito heredado, estrechado con lo que nombre la repregunta.

    Lo que la pregunta nombra MANDA sobre lo heredado (si digo «y en Portugal» quiero Portugal, no el país de antes);
    lo que no nombra se conserva. Devuelve también qué campos se han heredado, para poder decirlo en la respuesta.
    """
    out = replace(base)
    inherited = [f for f in Scope.FIELDS if getattr(base, f)]
    if named is not None:
        for f in Scope.FIELDS:
            value = getattr(named, f)
            if value:
                setattr(out, f, value)
                if f in inherited:
                    inherited.remove(f)
        # un nodo nuevo nombrado por la repregunta sustituye al heredado, no se cuelga de él
        if named.path:
            out.path = named.path
    return out, inherited


LABELS = {
    "path": "unidad",
    "country": "país",
    "industry": "industria",
    "level": "Management Level Group",
    "mgmt_level": "Management Level",
    "job_family": "Job Family Group",
}


def describe(scope: Scope, fields: list[str]) -> str:
    """«Digital Core (unidad)» — cómo se nombra lo heredado dentro de «He entendido»."""
    return ", ".join(f"{getattr(scope, f)} ({LABELS[f]})" for f in fields if getattr(scope, f))


def example_question(base: Scope | None, question: str) -> str:
    """Una pregunta completa equivalente, para ofrecérsela al usuario cuando hay que rehacerla."""
    if base is not None and base.filtered:
        return f"¿Cómo va el cargable de {base.label()}?"
    return "¿Cómo va el cargable de Digital Core?"


def read(question: str, load: StoredLoad) -> Reading:
    """Lo que la repregunta nombra por su cuenta (puede no nombrar nada: «y por país»)."""
    return read_scope(question, load)


def wants(question: str) -> tuple[str | None, str | None]:
    """Qué pide la repregunta: intención y dimensión, si las trae."""
    return intent_of(question), dimension_of(question)
