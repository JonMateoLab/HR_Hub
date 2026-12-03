"""The portal's lens-filter keys (frontend/src/lib/filters.ts) are the backend's (ADR-0028).

TRACE: REQ FR-06; ADR-0028
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.api import filters as F

FILTERS_TS = Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "filters.ts"


def test_frontend_lens_filter_keys_are_the_backends():
    if not FILTERS_TS.exists():
        pytest.skip(f"SKIPPED (not passed): {FILTERS_TS} not found")
    body = re.search(
        r"export const LENS_FILTER_KEYS[^{]*\{(.*?)\n\};", FILTERS_TS.read_text(encoding="utf-8"), re.S
    )
    if not body:
        # En esta copia `frontend/` es el portal de RR. HH. (Cargable, HC Plan...), no el de las lentes de SPP: ese
        # front no esta aqui, asi que su contrato no se puede comprobar. El fichero existe, pero es otro.
        pytest.skip("SKIPPED (not passed): the SPP lens frontend is not in this copy (frontend/ is the HR portal)")
    ts = {
        m.group(1): re.findall(r'"(\w+)"', m.group(2))
        for m in re.finditer(r'"?([\w-]+)"?:\s*\[([^\]]*)\]', body.group(1))
    }
    assert ts == {lens: [s.key for s in specs] for lens, specs in F.LENS_FILTERS.items()}
