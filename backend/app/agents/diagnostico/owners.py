"""Owner of an alert node: the Responsable block code(s) (NS, JMP, AM, JC, BP, AG, MO) that carry it (B7).

The Sub-Ind -> block map is read from the config, never typed here: config/lenses.yaml `responsable` parts name the
engine view of each block and that view's `Sub-Ind` filter lists the Sub-Inds it owns. Names behind the codes are
pending (D6): only codes are shown.

Resolution order for one node: (1) a label of its path that is a block code or a Sub-Ind of a block (Sub-CG and
Sub-Ind labels coincide for the Sub-CGs the blocks own); (2) otherwise the Sub-Inds that contribute most to the
alert's gap (>= 25 % of the adverse contributions, at most two), each mapped to its block; a Sub-Ind that no block
owns (TRV, Airbus, PORTUGAL...) is a cuenta paralela, managed in parallel to the portfolios (K-078): reported as
"Fuera de portfolio · <Sub-Ind>" (neutral, never a data warning), never silently dropped.

TRACE: REQ FR-09; review 2026-10-27 B7; D6
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from app import parallel as PAR
from app.paths import CONFIG_DIR, VIEWS_DIR

OWNER_DIM = "Sub-Ind"
MIN_SHARE = 0.25
MAX_OWNERS = 2
NO_BLOCK = PAR.OUT_OF_PORTFOLIO


def _fold(x: Any) -> str:
    return str(x).strip().casefold()


@lru_cache(maxsize=1)
def block_map() -> tuple[dict[str, str], tuple[str, ...]]:
    """({folded Sub-Ind -> block code}, block codes in lenses.yaml order)."""
    lenses = yaml.safe_load((CONFIG_DIR / "lenses.yaml").read_text(encoding="utf-8"))["lenses"]
    parts = lenses.get("responsable", {}).get("parts", [])
    out: dict[str, str] = {}
    codes: list[str] = []
    for p in parts:
        code = str(p["label"])
        codes.append(code)
        raw = yaml.safe_load((VIEWS_DIR / f"{p['view']}.yaml").read_text(encoding="utf-8"))
        for sub in (raw.get("filters", {}).get(OWNER_DIM) or {}).get("include") or []:
            out[_fold(sub)] = code
    return out, tuple(codes)


def block_of(label: Any) -> str | None:
    subs, codes = block_map()
    f = _fold(label)
    for c in codes:
        if _fold(c) == f:
            return c
    return subs.get(f)


def from_path(labels: list[str]) -> list[str]:
    """Block codes named by the path of a node (first match wins)."""
    for lab in labels:
        b = block_of(lab)
        if b:
            return [b]
    return []


def from_contributions(pairs: list[tuple[str, float]]) -> tuple[list[str], list[str]]:
    """(block codes, unowned Sub-Ind labels) of the main Sub-Ind contributions (already sign-filtered, worst first)."""
    total = sum(abs(v) for _, v in pairs)
    if not pairs or total <= 0:
        return [], []
    codes: list[str] = []
    unowned: list[str] = []
    for i, (lab, v) in enumerate(pairs[:MAX_OWNERS]):
        if i > 0 and abs(v) / total < MIN_SHARE:
            break
        b = block_of(lab)
        if b and b not in codes:
            codes.append(b)
        elif not b and lab not in unowned:
            unowned.append(lab)
    return codes, unowned


def _labelled(code: str) -> str:
    """ "NS · María P." once an admin assigns managers in Usuarios y bloques (ADR-0036); "NS" until then."""
    try:
        from app.users import owner_label  # lazy: the users store imports app.api.identity
    except ImportError:  # pragma: no cover
        return code
    return owner_label(code)


def _parallel_labelled(value: str) -> str:
    """ "Fuera de portfolio · Sonae" (+ the manager once an admin assigns one in Usuarios y bloques)."""
    try:
        from app.users import parallel_label  # lazy, as above
    except ImportError:  # pragma: no cover
        return PAR.label(value)
    return parallel_label(value)


def _is_small_bucket(lab: str) -> bool:
    """The "0" / Not Assigned bucket is the small-accounts portfolio (K-074), not a parallel account (K-078)."""
    f = _fold(lab)
    return f in {"", "0", "not assigned", "pequeñas cuentas", "pequeñas cuentas (sin cliente)"}


def display(codes: list[str], unowned: list[str]) -> str | None:
    parts = [_labelled(c) for c in codes] + [
        "Pequeñas cuentas (sin cliente)" if _is_small_bucket(lab) else _parallel_labelled(lab)
        for lab in unowned
    ]
    if not parts:
        return None
    return " · ".join(parts)
