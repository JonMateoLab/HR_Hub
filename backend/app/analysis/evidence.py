"""FactBook: the only place where engine numbers become citable facts (id, display, provenance).

Facts are created lazily (`of_total`, `of_row`, `derived`), so the evidence pack contains exactly what the
analyzer cites. The display string is `catalog.value_obj(...).display` (es-ES, unit included): the writer
may quote it verbatim and the verifier matches it.

TRACE: REQ FR-11 (TDS §7); NFR-07; ADR-0006, ADR-0025
"""

from __future__ import annotations

from typing import Any

from app.agents.consulta import catalog as C
from app.analysis.contracts import AggregateResult, AggregateRow, Evidence, Fact, Provenance


class FactBook:
    def __init__(self, load_id: str, periods: int = 1):
        self.load_id = load_id
        self.periods = periods
        self.facts: list[Fact] = []
        self._memo: dict[tuple[Any, ...], Fact] = {}
        self._requests: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------ creation
    def _add(self, key: tuple[Any, ...], label: str, path: str, metric: str, value: float | None, unit: str,
             display: str, request_hash: str) -> Fact:  # fmt: skip
        if key in self._memo:
            return self._memo[key]
        f = Fact(
            id=f"F{len(self.facts) + 1}",
            label=label,
            path=path,
            metric=metric,
            value=value,
            unit=unit,
            display=display,
            provenance=Provenance(load_id=self.load_id, request_hash=request_hash),
        )
        self.facts.append(f)
        self._memo[key] = f
        return f

    def register_request(self, res: AggregateResult) -> None:
        self._requests[res.request_hash] = res.request.model_dump()

    def of_total(self, res: AggregateResult, metric: str, label: str | None = None) -> Fact:
        raw = res.total.get(metric)
        o = C.value_obj(raw, C.display_unit(metric, res.units[metric]))
        scope = _scope(res.request.filters)
        return self._add(
            ("total", res.request_hash, metric),
            label or f"{metric}" + (f" · {scope}" if scope else " · total"),
            f"{metric} | {scope or 'total'}",
            metric,
            o["value"],
            o["unit"],
            o["display"],
            res.request_hash,
        )

    def of_row(self, res: AggregateResult, row: AggregateRow, metric: str, group_label: str) -> Fact:
        raw = row.values.get(metric)
        o = C.value_obj(raw, C.display_unit(metric, res.units[metric]))
        dims = "/".join(res.request.group_by)
        return self._add(
            ("row", res.request_hash, tuple(sorted(row.group.items())), metric),
            f"{metric} · {group_label}",
            f"{metric} | por {dims} | {group_label}",
            metric,
            o["value"],
            o["unit"],
            o["display"],
            res.request_hash,
        )

    def derived(
        self, key: str, label: str, metric: str, raw: float | None, engine_unit: str, source: str
    ) -> Fact:
        """A figure computed by the analyzer from engine figures (share, split, remainder). `source` = request hash."""
        o = C.value_obj(raw, engine_unit)
        return self._add(
            ("derived", key, source),
            label,
            f"derivado | {key}",
            metric,
            o["value"],
            o["unit"],
            o["display"],
            source,
        )

    def count(self, key: str, label: str, metric: str, n: int, source: str) -> Fact:
        """A row count shown as «1.234 filas» (es-ES thousands)."""
        from app.agents.diagnostico.engine import fmt_num

        return self._add(
            ("count", key, source),
            label,
            f"recuento | {key}",
            metric,
            float(n),
            "filas",
            f"{fmt_num(float(n))} filas",
            source,
        )

    def text(self, key: str, label: str, metric: str, text: str, source: str) -> Fact:
        return self._add(("text", key, source), label, f"texto | {key}", metric, None, "text", text, source)

    # ------------------------------------------------------------ output
    def evidence(self) -> Evidence:
        return Evidence(
            facts=list(self.facts),
            requests=[{"request_hash": h, "request": r} for h, r in self._requests.items()],
            periods=self.periods,
        )


def _scope(filters: dict[str, Any]) -> str:
    return ", ".join(f"{k}={'|'.join(v) if isinstance(v, list) else v}" for k, v in filters.items())
