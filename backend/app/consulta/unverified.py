"""Why a Consulta v2/v1 answer was hidden, in USER terms (UX review S1).

The verifier's `reasons` are internal strings (they quote plan metrics, group names and figures of the rejected
answer). They never reach the user: they are mapped to a CLOSED set of categories, each with a fixed Spanish text
that carries no figure, no name and no internal term. An unknown or empty reason maps to `other`.

TRACE: REQ FR-11, FR-14 (TDS §7); UX review CONVERSATION-UX-REVIEW §3.2
"""

from __future__ import annotations

import re

REASON_TEXTS: dict[str, str] = {
    "followup_lost": "No he podido mantener el contexto de tu pregunta anterior.",
    "figure_check": "Una cifra de la respuesta no coincidía con lo que calculó el motor.",
    "period_mismatch": "No he podido comprobar que el periodo de la respuesta sea el de tu pregunta.",
    "table_incomplete": "No he podido comprobar que la tabla incluya todos los elementos pedidos.",
    "metric_mismatch": "No he podido comprobar que la medida de la respuesta sea la que pides.",
    "perimeter_mismatch": "No he podido comprobar que el perímetro de la respuesta sea el de tu pregunta.",
    "other": "El resultado no coincidió con lo que calculó el motor.",
}
HEADLINE = "No he podido comprobar esta respuesta, así que no la muestro."

# Ordered: the first category with a matching pattern wins for a given reason; across reasons the first reason wins.
_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "followup_lost",
        re.compile(r"seguimiento|contexto de la conversación|tras .* mantiene esa métrica", re.I),
    ),
    ("figure_check", re.compile(r"cifra implausible|cifras sin respaldo", re.I)),
    (
        "period_mismatch",
        re.compile(r"otro periodo|«este mes»|año en curso|vs el año pasado|año pasado", re.I),
    ),
    (
        "table_incomplete",
        re.compile(
            r"no nombra \d+ de|omite \d+ de|muestra \d+ de|recuento total|filas a 0|lista vacía|"
            r"no tiene ninguna fila|no cuadran con la desviación",
            re.I,
        ),
    ),
    (
        "metric_mismatch",
        re.compile(
            r"pide .* y el plan no lo|métrica del plan|no muestra .* que la pregunta pide|no tiene .* que el motor|"
            r"no la calcula|no los calcula|no nombra la parte|meses de backlog|\bGILC\b|no trae algo|"
            r"descomposición|se presenta como el (mayor|menor)",
            re.I,
        ),
    ),
    (
        "perimeter_mismatch",
        re.compile(
            r"perímetro|pregunta (nombra|excluye|compara|restringe)|plan no (filtra|usa|deja)|desglose por|"
            r"es un Cluster|pequeñas cuentas",
            re.I,
        ),
    ),
]


def reason_code(reasons: list[str] | None) -> str:
    """Closed category of the first reason that matches a known pattern; `other` when none does."""
    for r in reasons or []:
        if not isinstance(r, str):
            continue
        for code, pat in _RULES:
            if pat.search(r):
                return code
    return "other"


def unverified_view(reasons: list[str] | None) -> dict[str, str]:
    code = reason_code(reasons)
    return {"reason_code": code, "reason_text": REASON_TEXTS[code]}
