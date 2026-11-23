"""Business-language chart titles: "<measure label> por <dimension label>" instead of raw column names."""

from __future__ import annotations

import re

# Dimension display labels (lowercase nouns; acronyms keep their case). Unlisted columns fall back to the column name.
DIMENSION_LABELS: dict[str, str] = {
    "Master Client Level 1 Name": "cliente",
    "Master Client Level 1#": "cliente",
    "Master Client Level 2 #": "cliente nivel 2",
    "Master Client L2 Name": "cliente nivel 2",
    "Customer": "cliente",
    "Sub-CG": "Sub-CG",
    "Sub-Ind": "Sub-Ind",
    "Industry": "industria",
    "Industry Segment": "sector",
    "Cluster": "cluster",
    "MM-Cluster": "cluster Mid Market",
    "Portfolio": "cartera",
    "Segment": "segmento",
    "G Bucket": "segmento G",
    "Service Group": "grupo de servicio",
    "Service Dimension": "dimensión de servicio",
    "Type of Work": "tipo de trabajo",
    "Country/ Location": "país",
    "Quarter": "trimestre",
    "Month": "mes",
    "Responsible Delivery": "entidad de entrega",
    "Client Classification": "clasificación de cliente",
    "New Growth Strategy": "estrategia de crecimiento",
}


def dimension_label(column: str) -> str:
    return DIMENSION_LABELS.get(column, column)


def measure_label(metric: str) -> str:
    """'Sales B/(W) Plan' -> 'Sales vs plan'; 'CCI% B/(W) LFY' -> 'CCI% vs LFY'; others unchanged."""
    m = re.match(r"^(.*?)\s*B/\(W\)\s*(Plan|LFY)(?:\s+(Operations))?$", metric)
    if not m:
        return metric
    base, ref, variant = m.groups()
    ref_txt = "plan" if ref == "Plan" else "LFY"
    out = f"{base} vs {ref_txt}".strip()
    return f"{out} ({variant})" if variant else out


def chart_title(metric: str, dims: list[str] | tuple[str, ...], *, suffix: str = "", prefix: str = "") -> str:
    by = " / ".join(dimension_label(d) for d in dims)
    return (
        f"{prefix}{measure_label(metric)} por {by}{suffix}"
        if by
        else f"{prefix}{measure_label(metric)}{suffix}"
    )
