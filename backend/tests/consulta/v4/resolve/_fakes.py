"""Fakes of the v3 resolve tests (shared by tests/consulta/v4/ingress too). UNIT lane: a `FakeData` built from the shipped semantic layer (its curated client
aliases and measured dimension values are already in git) plus a few invented Cluster / MM-Cluster / Country labels.
DATA lane: the same `Lexicon` over the REAL Sep FY27 close through `EngineDataAccess` (skips with a reason when
../sources is missing)."""

from __future__ import annotations

from functools import lru_cache

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.resolve.lexicon import Lexicon

EXTRA_VALUES = {
    "Cluster": ["Consumer", "Pharma", "Top Client", "Transportation", "Travel & Hospitality", "Defense"],
    "MM-Cluster": ["Consumer", "Transportation", "Life Sciences", "PRD-Portugal", "Travel & Hospitality"],
    "Country/ Location": ["N/A", "Portugal", "Spain"],
    "Industry Segment": ["Industrials", "Life Sciences", "Not Assigned"],
    "Sub-Ind": ["Acciona", "Puig", "Ferrovial", "LS", "CGS"],
}


class FakeData:
    """The slice of `DataAccess` the lexicon needs, over invented + yaml labels."""

    def __init__(self, load_id: str = "load-1", extra: dict[str, list[str]] | None = None):
        self.load_id = load_id
        self.period_label = "Sep FY27"
        self._layer = load_semantic_layer()
        self._extra = {**EXTRA_VALUES, **(extra or {})}

    def period_tokens(self) -> set[str]:
        return {"sep", "fy27", "q1", "septiembre", "september"}

    def dimension_values(self, dim: str, limit: int = 40) -> list[str]:
        if dim in self._extra:
            return list(self._extra[dim])
        if dim == "Master Client Level 1 Name":
            names = set(self._layer.entities["master_client_l1"]["aliases"].values())
            return sorted(names | {"SONAE GROUP", "AIRBUS GROUP", "ZZ INDUSTRIES HOLDING"})
        d = self._layer.dimension(dim)
        return list(d.values) if d is not None else []


@lru_cache(maxsize=1)
def build_lexicon() -> Lexicon:
    return Lexicon.build(load_semantic_layer(), FakeData())
