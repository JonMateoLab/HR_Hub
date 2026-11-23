"""Mi panel wire schemas (strict: unknown fields are 422). TRACE: ADR-0042"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Short = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Format = Literal["all", "chart", "table", "kpi"]
Width = Literal["full", "half"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PinConsulta(Strict):
    """Pin the answer of one stored turn: the server reads the executed plan from the turn (never from the client)."""

    kind: Literal["consulta"]
    conversation_id: Id
    turn_id: Id
    format: Format = "all"  # which components of the answer the card keeps drawing
    title: Annotated[str, StringConstraints(max_length=400)] | None = None


class PinLens(Strict):
    kind: Literal["lens"]
    lens: Id
    filters: dict[Short, Annotated[str, StringConstraints(max_length=120)]] = Field(
        default_factory=dict, max_length=12
    )
    lens_filters: dict[Short, Annotated[str, StringConstraints(max_length=120)]] = Field(
        default_factory=dict, max_length=12
    )
    section_id: Id | None = None  # None = the lens' headline section
    title: Annotated[str, StringConstraints(max_length=400)] | None = None


PinRequest = Annotated[PinConsulta | PinLens, Field(discriminator="kind")]


class CardPatch(Strict):
    title: Annotated[str, StringConstraints(max_length=400)] | None = None
    order: int | None = Field(default=None, ge=0, le=1000)  # new 0-based position
    width: Width | None = None  # "full" (default) | "half": two half cards sit side by side


class CardOut(Strict):
    id: str
    kind: Literal["consulta", "lens"]
    title: str
    position: int
    created_at: str
    owner: str
    source: dict[str, Any]
    definition: dict[str, Any]
    width: Width = "full"


class PinResult(Strict):
    card: CardOut
    created: bool  # False = the same definition was already in Mi panel


class HowItWasComputed(Strict):
    """«Cómo se calculó»: the same traceability as an answer (perimeter, measures, rows, engine calls)."""

    understood: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    perimeter: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    rows: int | None = None
    sources: list[str] = Field(default_factory=list)  # engine tool names behind each component
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    load_id: str | None = None


class CardRender(Strict):
    id: str
    kind: Literal["consulta", "lens"]
    title: str
    status: Literal["ok", "stale"]
    source_line: str
    period: str | None
    error: str | None = None  # status=stale: «Esta tarjeta ya no se puede recalcular: …»; no figures are sent
    components: list[dict[str, Any]] = Field(
        default_factory=list
    )  # consulta: chart / table / kpi (UiComponent)
    lens: dict[str, Any] | None = (
        None  # lens: {layout, cards, section, provisional, reclassified_nodes, lens_filters}
    )
    how: HowItWasComputed | None = None
