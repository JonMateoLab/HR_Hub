"""Response schema of GET /api/close-draft (ADR-0032). The models live in app.close_draft.models (they are the
generator's own contract); this module is the API-facing name, re-exported from app.api.schemas.

TRACE: REQ FR-15; ADR-0032
"""

from __future__ import annotations

from app.close_draft.models import (
    CloseDraft as CloseDraftResponse,
)
from app.close_draft.models import (
    DraftFact,
    DraftPlaceholder,
    DraftSection,
    ProseStatus,
)

__all__ = ["CloseDraftResponse", "DraftFact", "DraftPlaceholder", "DraftSection", "ProseStatus"]
