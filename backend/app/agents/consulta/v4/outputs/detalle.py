"""`detalle`: a table of groups with several measures (the v2 intent of that name, a `valor` with a group-by).

The design has no `detalle` output: it is a `valor` or `ranking` with `group_by` and several measures (§13 P1), so
this module is the shared body of those two when the answer is a list of groups, and it is registered under no
output name of its own.
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import OutputDoc
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs import ranking
from app.agents.consulta.v4.outputs.base import OutputContext


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    return ranking.build(res, ctx, output="valor")
