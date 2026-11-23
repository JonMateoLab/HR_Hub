"""Draft context: registers every quoted figure as a Fact and every gap as a Placeholder.

A figure can only enter the prose through `Ctx.money/pct/bps/ratio`, so `facts` is exactly the set of figures the
text states (the Writer verifier of Consulta v2 checks the optional prose against it). A gap can only enter through
`Ctx.ext/Ctx.cause`: the inline text is literal, so the UI highlights it and nothing is invented.

TRACE: REQ FR-15; non-negotiables 2, 6; K-075; ADR-0032
"""

from __future__ import annotations

from app.agents.diagnostico.engine import fmt_num
from app.close_draft import fmt
from app.close_draft.models import DraftFact, DraftPlaceholder, FactUnit

EXTERNAL_PREFIX = "requiere dato externo"
CAUSE_TEXT = "[causa: completar]"
NS = "n/s"  # undefined figure (zero denominator / no source): written as text, never registered as a Fact


class Ctx:
    def __init__(self) -> None:
        self.section = ""
        self.facts: list[DraftFact] = []
        self.placeholders: list[DraftPlaceholder] = []
        self._by_key: dict[tuple[str, str, str], DraftFact] = {}

    # ------------------------------------------------------------ figures
    def _add(
        self, metric: str, scope: str, unit: FactUnit, value: float | None, display: str, short: str
    ) -> DraftFact:
        key = (metric, scope, unit)
        hit = self._by_key.get(key)
        if hit is not None and hit.display == display:
            return hit
        label = metric if scope == "Total" else f"{metric} · {scope}"
        f = DraftFact(
            id=f"F{len(self.facts) + 1}",
            label=label,
            metric=metric,
            scope=scope,
            value=value,
            unit=unit,
            display=display,
            short=short,
            section=self.section,
        )
        self.facts.append(f)
        self._by_key.setdefault(key, f)
        return f

    def money(
        self, metric: str, k: float | None, scope: str = "Total", *, signed: bool = False, exact: bool = False
    ) -> str:
        """k$ figure. `exact` writes the engine precision (2 decimals) instead of M$: bridges that must add up.
        An undefined figure (None) is written "n/s" and is not a Fact."""
        if k is None:
            return NS
        f = self._add(
            metric,
            scope,
            "k$",
            round(k, 2),
            fmt.display_money(k, signed),
            fmt.short_money(k, signed),
        )
        return f.display if exact else (fmt.short_money(k, signed))

    def pct(
        self, metric: str, ratio: float | None, scope: str = "Total", *, digits: int = 1, signed: bool = False
    ) -> str:
        if ratio is None:
            return NS
        v = round(ratio * 100, 2)
        f = self._add(
            metric, scope, "%", v, f"{fmt_num(v, 2, signed)} %", fmt.short_pct(ratio * 100, digits, signed)
        )
        return f.short

    def bps(self, metric: str, frac: float | None, scope: str = "Total") -> str:
        if frac is None:
            return NS
        v = round(frac * 10_000)
        f = self._add(metric, scope, "bps", float(v), fmt.short_bps(v), fmt.short_bps(v))
        return f.short

    def ratio(self, metric: str, x: float | None, scope: str = "Total") -> str:
        if x is None:
            return NS
        f = self._add(metric, scope, "ratio", round(x, 2), fmt_num(x, 2), fmt.short_ratio(x))
        return f.short

    # ------------------------------------------------------------ gaps
    def ext(self, what: str, hint: str = "") -> str:
        text = f"[{EXTERNAL_PREFIX}: {what}]"
        self._ph("external", text, hint or what)
        return text

    def cause(self, hint: str) -> str:
        self._ph("cause", CAUSE_TEXT, hint)
        return CAUSE_TEXT

    def _ph(self, kind: str, text: str, hint: str) -> None:
        self.placeholders.append(
            DraftPlaceholder(
                id=f"P{len(self.placeholders) + 1}",
                kind=kind,  # type: ignore[arg-type]
                text=text,
                hint=hint,
                section=self.section,
            )
        )
