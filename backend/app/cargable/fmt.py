"""Spanish number formats for the texts the API writes (Consulta answers, report summary): «1.234,5», «85,7 %», «−0,4 pp».

The portal formats its own tables in the browser; this is only for sentences built on the server.
"""

from __future__ import annotations


def num(x: float, d: int = 1) -> str:
    """«1.234,5» with the real minus sign; a value that rounds to zero never prints as «−0,0»."""
    s = f"{abs(x):,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return ("−" if x < 0 and float(s.replace(".", "").replace(",", ".")) != 0 else "") + s


def pct(x: float | None) -> str:
    """A 0-1 fraction as «85,7 %»."""
    return "Sin dato" if x is None else f"{num(x * 100)} %"


def pp(x: float | None) -> str:
    """Percentage points with sign: «+1,3 pp», «−0,4 pp»."""
    return "Sin dato" if x is None else f"{'+' if x > 0 else ''}{num(x)} pp"


def kusd(x: float | None) -> str:
    """Thousands of dollars with sign: «−194,9 $K»."""
    return "Sin dato" if x is None else f"{'+' if x > 0 else ''}{num(x)} $K"
