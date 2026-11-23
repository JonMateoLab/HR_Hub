"""`acciones`: «¿qué hago esta semana?» — the alerts of the perimeter, the Missing Rev to chase and the clients with the
biggest gap (design §5.4, ISSUE-029), read from the portal's own Diagnóstico / «Mi cartera» functions and built with the
same machinery as `meta` (facts with the request that produced them, template ids, a table of fact ids).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.4; v2/adapter.py actions
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import OutputDoc
from app.agents.consulta.v4.meta.model import MetaData
from app.agents.consulta.v4.outputs.meta import build_meta


def build_acciones(md: MetaData, load_id: str, period_label: str | None = None) -> OutputDoc:
    return build_meta(md, load_id, period_label, output="acciones")
