"""Strict mirror of the UiComponent contract of frontend/src/lib/types.ts (the API carries `components: list[dict]`)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class V(_S):
    value: float | None
    unit: Literal["k$", "k€", "%", "pp", "count"]
    display: str


class Source(_S):
    tool: str
    args_hash: str


class Point(_S):
    label: str
    value: float | None
    role: Literal["start", "delta", "end"] | None = None


class Series(_S):
    name: str
    points: list[Point]


class Chart(_S):
    id: str
    type: Literal["chart"]
    kind: Literal["bar", "line", "stacked_bar", "waterfall"]
    title: str
    subtitle: str | None = None
    unit: Literal["k$", "k€", "ratio", "pp", "%", "count"]
    series: list[Series]
    source: Source


class Col(_S):
    key: str
    label: str
    unit: str | None = None


class Row(_S):
    label: str
    path: str
    values: dict[str, V]
    drill_link: str | None = None


class Table(_S):
    id: str
    type: Literal["table"]
    subtitle: str | None = None
    title: str | None = None
    columns: list[Col]
    rows: list[Row]
    rows_total: int | None = None
    total: dict[str, V] | None = None
    source: Source


class Delta(_S):
    abs: V
    pct: V | None


class Kpi(_S):
    id: str
    type: Literal["kpi"]
    subtitle: str | None = None
    label: str
    value: V
    unit: str
    vs_plan: Delta | None = None
    vs_lfy: Delta | None = None
    source: Source


class Alert(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    rule: str
    level: str
    path: str
    severity: str
    value: V
    gap: V
    contributors: list[dict[str, Any]]
    action: str


class AlertList(_S):
    id: str
    type: Literal["alert_list"]
    subtitle: str | None = None
    title: str | None = None
    alerts: list[Alert]
    source: Source | None = None


_BY_TYPE = {"chart": Chart, "table": Table, "kpi": Kpi, "alert_list": AlertList}


def validate_component(c: dict[str, Any]) -> None:
    _BY_TYPE[c["type"]].model_validate(c)
