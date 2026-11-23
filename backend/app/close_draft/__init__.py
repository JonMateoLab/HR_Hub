"""Borrador del comentario de cierre (ADR-0032): texto determinista del cierre, con las cifras del motor.

TRACE: REQ FR-15 (propuesta); K-070..K-077; ADR-0032
"""

from importlib import import_module
from typing import Any

# Lazy exports: app.api.schemas re-exports app.close_draft.models, and the generator imports app.api.*,
# so importing the package eagerly would close an import cycle (schemas -> close_draft -> api.nodes -> schemas).
_EXPORTS = {
    "build_draft": "app.close_draft.generator",
    "CloseDraft": "app.close_draft.models",
    "render_eml": "app.close_draft.render",
    "render_html": "app.close_draft.render",
    "render_md": "app.close_draft.render",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(name)
    return getattr(import_module(_EXPORTS[name]), name)
