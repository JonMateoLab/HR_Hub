"""Output constructors of Consulta v3 (design §5.4): one per output type, `StepResult -> OutputDoc`.

Built: valor, ranking, conteo, comparar, composicion (the P1 scope, plus composicion of P3), and puente /
contribucion. `drivers` and the P4 outputs (acciones, meta, definicion, aclarar, sin_fuente) raise
`NotImplementedOutput`: the interface is here, the body is not.
"""

from __future__ import annotations

import logging

from app.agents.consulta.v4.answer.doc import OutputDoc
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs import (
    comparar,
    composicion,
    conteo,
    contribucion,
    drivers,
    puente,
    ranking,
    valor,
)
from app.agents.consulta.v4.outputs.base import Builder, NotImplementedOutput, OutputContext
from app.engine.decompose import DecomposeError

log = logging.getLogger(__name__)


def _not_built(name: str, phase: str) -> Builder:
    def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
        raise NotImplementedOutput(f"La salida {name!r} no está construida todavía ({phase}).")

    return build


BUILDERS: dict[str, Builder] = {
    "valor": valor.build,
    "ranking": ranking.build,
    "conteo": conteo.build,
    "composicion": composicion.build,
    "comparar": comparar.build,
    "puente": puente.build,
    "contribucion": contribucion.build,
    "drivers": drivers.build,
    "acciones": _not_built("acciones", "P4"),
    "meta": _not_built("meta", "P4"),
    "definicion": _not_built("definicion", "P4"),
    "aclarar": _not_built("aclarar", "P4"),
    "sin_fuente": _not_built("sin_fuente", "P4"),
}


def build_output(res: StepResult, ctx: OutputContext) -> OutputDoc:
    builder = BUILDERS.get(res.output)
    if builder is None:
        raise NotImplementedOutput(f"Salida desconocida: {res.output!r}")
    try:
        return builder(res, ctx)
    except DecomposeError as e:  # an undefined input or a zero base: «Sin fuente», never an invented figure
        log.warning("output %s declined: %s", res.output, e, exc_info=True)
        raise NotImplementedOutput(f"{res.output}: sin dato para descomponer ({e})") from e


__all__ = ["BUILDERS", "NotImplementedOutput", "OutputContext", "build_output"]
