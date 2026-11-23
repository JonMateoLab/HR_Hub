"""Cuentas paralelas a los portfolios: the Sub-Ind values that belong to no Responsable block (Airbus, TRV, PORTUGAL,
Amadeus, Sonae, SONACA...) are managed IN PARALLEL to the 7 portfolios (user, 2026-10-27, K-078). They are not
unmapped data: the UI says "Fuera de portfolio · <nombre>", neutral, never "Sin bloque".

Dependency-free on purpose (imported by the diagnostico agent, the Missing Rev API and the users store).

TRACE: REQ FR-09, FR-15; ISSUE-027; ADR-0035; ADR-0036; K-078
"""

from __future__ import annotations

OUT_OF_PORTFOLIO = "Fuera de portfolio"
FILTER_VALUE = "fuera-portfolio"  # preferred value of the `responsable` filter
LEGACY_FILTER_VALUE = "sin-bloque"  # still accepted (old links, bookmarks)
FILTER_VALUES = (FILTER_VALUE, LEGACY_FILTER_VALUE)
PERIMETER_KEY = "parallel"  # Perimeter(key="parallel", value=<Sub-Ind>) in the users store


def is_out_filter(value: str | None) -> bool:
    return bool(value) and str(value).strip().lower() in FILTER_VALUES


SMALL_ACCOUNTS = (
    "Pequeñas cuentas (sin cliente)"  # the "0" bucket: portfolio plan without a client, not an account
)


def label(value: str, managers: list[str] | None = None) -> str:
    """ "Fuera de portfolio · Sonae" (+ " · María P." once somebody manages it)."""
    if str(value).strip() == "0":
        return SMALL_ACCOUNTS
    out = f"{OUT_OF_PORTFOLIO} · {str(value).strip()}"
    return f"{out} · {', '.join(managers)}" if managers else out
