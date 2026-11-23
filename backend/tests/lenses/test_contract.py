"""Contract of the lens page (ADR-0026): every kind has a data model; Section validates data against its kind.

SYNTHETIC payloads only.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api import schemas as S
from app.api.lens_models import SECTION_DATA, SECTION_KINDS


def _v(x=1.0, u="k$"):
    return {"value": x, "unit": u, "display": f"{x} {u}"}


def test_every_kind_has_a_data_model():
    assert set(SECTION_DATA) == set(SECTION_KINDS) and len(SECTION_KINDS) == 22


def test_section_rejects_data_of_another_kind():
    with pytest.raises(ValidationError):
        S.Section(
            id="x",
            kind="bridge",
            title="t",
            data={"nope": 1},
            provenance={"load_id": "l", "request_hash": "h"},
        )


def test_section_accepts_valid_no_source():
    s = S.Section(
        id="pipeline",
        kind="no_source",
        title="Pipeline",
        data={"metric": "Pipeline", "source_needed": "MME", "reason": "r"},
        provenance={"load_id": "l", "request_hash": "h"},
    )
    assert s.data["label"] == "Sin fuente" and s.components == [] and s.notes == []


def test_lens_page_extends_lens_response():
    assert issubclass(S.LensPage, S.LensResponse)
    assert {"cards", "view", "alerts", "thresholds", "provisional"} <= set(S.LensPage.model_fields)
    assert {"layout", "title", "question", "sections"} <= set(S.LensPage.model_fields)
