"""Number reading -> engine unit (design §3.3 QV-07 / QV-09, rules of §4.2).

The resolver reads a number with the unit the user wrote (`1 M$`, `50 %`, `2 pp`, `6 meses`, a bare `0,5`); this module
converts it to the unit the measure is calculated in. The LLM never sees the converted value: bind.py writes it into
`Threshold.value` + `Threshold.unit`.

Currency is never converted: a k€ reading on a k$ measure (or vice versa) is a QV-07, any other incompatibility QV-09.
"""

from __future__ import annotations

from dataclasses import dataclass

# unit as read -> factor to the engine unit of the same family
_MONEY_K = {"k$": 1.0, "M$": 1000.0, "$": 0.001}
_MONEY_KE = {"k€": 1.0, "M€": 1000.0, "€": 0.001}
_FRACTION = {"%": 0.01, "pp": 0.01, "bps": 0.0001}


class UnitError(ValueError):
    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


@dataclass(frozen=True)
class NumberInfo:
    """A number the resolver found in the question: value as written (decimal comma already parsed) + unit read."""

    id: str
    value: float
    unit: str | None = None  # k$ | M$ | $ | k€ | M€ | € | % | pp | bps | months | years | None (bare number)
    role: str = "quantity"  # count («los 3», «cuántos 5») | quantity (threshold candidate)


def to_engine(value: float, read: str | None, target: str, kind: str | None = None) -> float:
    """Convert; raise UnitError(QV-07 | QV-09) when the reading cannot be that measure's unit."""
    if target in ("k$", "k€"):
        own, other = (_MONEY_K, _MONEY_KE) if target == "k$" else (_MONEY_KE, _MONEY_K)
        if read in other:
            raise UnitError(
                "QV-07", f"El umbral viene en {read} y la medida va en {target}: no se mezclan k$ con k€."
            )
        if read in own:
            return value * own[read]
        if (
            read is None
        ):  # design §4.2: a bare amount is read in the measure's own unit (bind.py adds the note)
            return value
        raise UnitError(
            "QV-09", f"La medida va en {target} y el número no trae esa unidad.", "pide la unidad (k$, M$…)"
        )
    if target in ("ratio", "pp"):
        if kind in ("multiple", "multiple_dev"):  # B2B: a multiple shown in x («0,5», «1,2x»); «80 %» of a level is 0,8x
            if read in (None, "x"):
                return value
            if read == "%" and kind == "multiple":
                return value * _FRACTION["%"]
            if read != "bps":
                raise UnitError("QV-09", f"Un {read} no encaja en un B2B, que es un número (book to bill).", "usa un número sin unidad (0,5)")
        if read == "x":
            raise UnitError("QV-09", "Una x (múltiplo) no encaja en un porcentaje: usa % o pp.")
        if read in _FRACTION:
            return value * _FRACTION[read]
        if read is None and kind not in ("multiple", "multiple_dev"):
            raise UnitError("QV-09", "El número no trae unidad: usa % o pp para un porcentaje.")
        raise UnitError("QV-09", f"La unidad {read} no encaja en una medida de tipo {target}.")
    if target == "months":
        if read in (None, "months"):
            return value
        if read == "years":
            return value * 12
        raise UnitError("QV-09", f"La unidad {read} no encaja en una medida en meses.")
    if target == "count" and read is None:
        return value
    raise UnitError("QV-09", f"No hay conversión de {read!r} a {target}.")
