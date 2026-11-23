"""Decomposition arithmetic of Consulta v3, as pure functions (ADR-0038, hardening H1 F1).

The output constructors (`puente`, `drivers`, `contribucion`, `composicion`, `comparar`) used to do this math inline.
It lives here, next to `kpis.py`, so that (a) there is ONE rule per operation and (b) each rule has golden tests with
hand-computed values. The constructors only format and wire Fact ids.

Contract:

* Inputs are plain floats or mappings of column -> float. An UNDEFINED input (column missing, value `None`) raises
  `DecomposeError`; it is never coerced to 0 (an invented zero turns an identity into a trivially true 0 = 0).
* A zero base that makes a quotient undefined also raises `DecomposeError`. The only zero handled on purpose is the
  documented mix rule of `ratio_contributions`: a group with no revenue (on either side) enters / leaves the mix.
* Nothing here rounds except `display_plug`, whose whole point is the displayed precision (`display_precision`).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.4; K-013, K-074, ADR-0018; DOMAIN-CHECK items 4, 7, 9
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.analysis.display_precision import at_display, plug_display

DISPLAY_TOL = (
    0.005  # k$ / k€: below it an amount has no cent on screen; the one tolerance of producers and verifier
)
IDENTITY_TOL = 0.5  # k$: tolerance of a decomposition's identity against an engine column (display rounding)
DOMINANT = 0.5  # VC-13: a node carrying >= 50 % of |Δ|
MAX_SHARE = 10.0  # a share beyond ±1.000 % of a tiny gap is an artefact, never quoted

Bucket = Literal["small", "not_assigned"]


class DecomposeError(ValueError):
    """An input of a decomposition is undefined (missing column, None) or its base is zero. Never a figure."""


# ---------------------------------------------------------------- unmapped buckets (K-074)
def _fold(label: object) -> str:
    return "" if label is None else str(label).strip().casefold()


def bucket_of(label: object) -> Bucket | None:
    """Which unmapped bucket a group label is. Glossary: Sub-CG «0» is the small-accounts portfolio (plan held without
    client); the client «Not Assigned» (or no label at all) is rows with no client assigned. They are NOT the same
    thing and a bridge keeps them as two lines."""
    f = _fold(label)
    if f == "0":
        return "small"
    if f in ("", "not assigned"):
        return "not_assigned"
    return None


def is_unmapped(label: object) -> bool:
    """True for either bucket: the one predicate of postops, puente and drivers (was three copies)."""
    return bucket_of(label) is not None


# ---------------------------------------------------------------- inputs
def need(sums: Mapping[str, float | None], col: str) -> float:
    """The sum of `col`, or `DecomposeError` when the column is absent or undefined."""
    if col not in sums:
        raise DecomposeError(f"falta la columna {col!r}")
    v = sums[col]
    if v is None:
        raise DecomposeError(f"la columna {col!r} no tiene valor definido")
    return float(v)


def div(a: float, b: float, what: str = "cociente") -> float:
    if b == 0:
        raise DecomposeError(f"{what}: la base es 0")
    return a / b


# ---------------------------------------------------------------- shares, differences, bps
def share_of(v: float, total: float) -> float | None:
    """`v / total` as a quotable share, or None when it is not (no total, or an artefact beyond ±MAX_SHARE).
    ONE rule for puente, contribucion, drivers and composicion (DOMAIN-CHECK #9)."""
    if total == 0:
        return None
    s = v / total
    return s if abs(s) <= MAX_SHARE else None


def is_dominant(v: float, total: float) -> bool:
    """VC-13: |v| >= 50 % of |total|, whatever the sign (an offsetting node is named too). Uncapped on purpose."""
    return total != 0 and abs(v) >= DOMINANT * abs(total)


def difference(a: float, b: float) -> float:
    """Side 1 minus side 2 of two figures of the SAME unit (a ratio pair gives pp): never a ratio of ratios."""
    return a - b


def to_bps(d: float) -> float:
    """A fraction (0,0125) in basis points (125)."""
    return d * 10000.0


# ---------------------------------------------------------------- amount as a % of its base (pp of base)
def pct_of_base(
    sums: Mapping[str, float | None], num: Sequence[tuple[int, str]], den: str
) -> tuple[float, float]:
    """(Δ, base) of a group: Δ = Σ sign·column over `num`, base = column `den`. Raises when a column is undefined."""
    return sum(sign * need(sums, col) for sign, col in num), need(sums, den)


def pp_of_base(delta: float, base: float) -> float:
    """Contribution of a node in pp of the base: Δᵢ / base. Σ over nodes = Δ / base, the % asked."""
    return div(delta, base, "contribución en pp de la base")


# ---------------------------------------------------------------- ratio R = N/D against Rᵖ = Nᵖ/Dᵖ
@dataclass(frozen=True)
class RatioPart:
    c: float  # Nᵢ/D − Nᵖᵢ/Dᵖ : exact contribution to ΔR
    tasa: float  # wᵢ (Rᵢ − Rᵖᵢ)
    mezcla: float  # (wᵢ − wᵖᵢ) Rᵖᵢ
    realized: bool  # Dᵢ ≠ 0


def ratio_contributions(
    total: Mapping[str, float | None],
    rows: Sequence[Mapping[str, float | None]],
    cols: tuple[str, str, str, str],
) -> tuple[list[RatioPart], float]:
    """Per-node contribution to ΔR = N/D − Nᵖ/Dᵖ, and ΔR, from the sums. `cols` = (N, D, Nᵖ, Dᵖ).

    `cᵢ = Nᵢ/D − Nᵖᵢ/Dᵖ`, so `Σ cᵢ = ΔR` exactly (K-013). With `wᵢ = Dᵢ/D`, `wᵖᵢ = Dᵖᵢ/Dᵖ`: `tasaᵢ = wᵢ(Rᵢ − Rᵖᵢ)`
    and `mezclaᵢ = (wᵢ − wᵖᵢ)Rᵖᵢ`, `tasa + mezcla = c`. A node with no revenue or no plan revenue enters or leaves the
    mix: its whole contribution is `mezcla` (the one documented zero). A zero TOTAL base makes ΔR undefined: raises.
    """
    n_c, d_c, np_c, dp_c = cols
    N, D, Np, Dp = (need(total, c) for c in cols)
    parts: list[RatioPart] = []
    for r in rows:
        n, d, npl, dpl = (need(r, c) for c in cols)
        c = div(n, D, "base total de la tasa") - div(npl, Dp, "base total del plan")
        if d != 0 and dpl != 0:
            w, wp = d / D, dpl / Dp
            parts.append(RatioPart(c, w * (n / d - npl / dpl), (w - wp) * (npl / dpl), True))
        else:
            parts.append(RatioPart(c, 0.0, c, d != 0))
    return parts, div(N, D, "base total de la tasa") - div(Np, Dp, "base total del plan")


# ---------------------------------------------------------------- Contract CI = revenue x rate: volume / rate
def volume_rate_split(rev: float, rev_plan: float, ci: float, ci_plan: float) -> tuple[float, float]:
    """(volume, rate) with `volume + rate = CI − CIᵖ` exactly.

    volume = (Rev − Revᵖ) · CCI%ᵖ, rate = (CI − CIᵖ) − volume (= Rev · (CCI% − CCI%ᵖ) when both revenues exist).
    A plan with no revenue has no plan rate: raises (never a volume of 0 that dumps the whole gap into «rate»).
    """
    cci_plan = div(ci_plan, rev_plan, "CCI% del plan")
    vol = (rev - rev_plan) * cci_plan
    return vol, (ci - ci_plan) - vol


# ---------------------------------------------------------------- the bridge plug, at displayed precision
def bridge_plug(end: float, start: float, parts: Sequence[float]) -> float:
    """What closes `start + Σ parts + plug = end` AT DISPLAY precision (plan, Δ and real are rounded separately)."""
    return plug_display(end, start, parts)


def display_plug(total: float, parts_display: Sequence[float], scale: float = 1.0) -> float:
    """The «resto» of a contribution list, in display units (`scale` 100 for pp): `total·scale − Σ parts`, 2 dp."""
    return round(round(total * scale, 2) - sum(parts_display), 2)


def display_part(x: float, scale: float = 1.0) -> float:
    return round(x * scale, 2)


def identity_gap(values: Sequence[float], total: float) -> float:
    """|Σ values − total|: what an identity check compares to its tolerance."""
    return abs(sum(values) - total)


__all__ = [
    "DISPLAY_TOL", "IDENTITY_TOL", "DOMINANT", "MAX_SHARE", "DecomposeError", "RatioPart", "at_display",
    "bridge_plug", "bucket_of", "difference", "display_part", "display_plug", "div", "identity_gap",
    "is_dominant", "is_unmapped", "need", "pct_of_base", "pp_of_base", "ratio_contributions", "share_of",
    "to_bps", "volume_rate_split",
]  # fmt: skip
