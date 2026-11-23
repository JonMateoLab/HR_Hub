"""Expected Book1 schema (config/columns.yaml) and column-name normalisation.

TRACE: REQ FR-01, FR-02 (TDS §4); K-001
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

from app.paths import CONFIG_DIR


class ColumnSpec(BaseModel):
    name: str
    dtype: Literal["string", "float"]
    role: Literal["dimension", "metric"]


class Schema(BaseModel):
    source: str
    expected_columns: int
    columns: list[ColumnSpec]

    @property
    def names(self) -> list[str]:
        return [c.name for c in self.columns]

    @property
    def dimensions(self) -> list[str]:
        return [c.name for c in self.columns if c.role == "dimension"]

    @property
    def metrics(self) -> list[str]:
        return [c.name for c in self.columns if c.role == "metric"]


def normalise_column_name(name: object) -> str:
    """'CTD\\nRev' -> 'CTD Rev' (TDS §4)."""
    return " ".join(str(name).split())


@lru_cache(maxsize=4)
def load_schema(path: Path | None = None) -> Schema:
    p = path or CONFIG_DIR / "columns.yaml"
    return Schema.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
