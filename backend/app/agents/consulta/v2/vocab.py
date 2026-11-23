"""Compact vocabulary for the Planner, generated from config/semantic_layer.yaml (never hand-typed).

TRACE: REQ FR-11 (TDS §7); ADR-0010, ADR-0025
"""

from __future__ import annotations

from collections.abc import Callable

from app.agents.consulta.semantic import load_semantic_layer
from app.engine.kpis import KPI_SPECS

MAX_INLINE_VALUES = 12


MAX_DYNAMIC_VALUES = 30


def render_planner_vocabulary(values_fn: Callable[[str], list[str]] | None = None) -> str:
    """`values_fn(dim)` supplies the measured labels of mid-cardinality dimensions (MM-Cluster, Sub-Ind...) from
    the loaded data, so the planner can map «Transportation» to MM-Cluster instead of guessing."""
    L = load_semantic_layer()
    out = ["### Métricas (nombre exacto · unidad · sinónimos)"]
    for k in L.kpis:
        syn = f" · {', '.join(k.synonyms)}" if k.synonyms else ""
        out.append(f"- {k.key} [{'%' if k.unit == 'ratio' else k.unit}]{syn}")
    kpi_keys = {s.key for s in KPI_SPECS}
    for col, unit in L.extra_additive().items():
        if col not in kpi_keys:
            out.append(f"- {col} [{unit}]")
    out += ["", "### Dimensiones agrupables / filtrables (nombre exacto · sinónimos · valores)"]
    for d in L.dimensions:
        if not d.groupable or d.kind == "id":
            continue
        syn = ", ".join([*d.es, *d.en][:4])
        shown = d.values if d.values and len(d.values) <= MAX_INLINE_VALUES else []
        if not shown and values_fn and (d.cardinality or 999) <= MAX_DYNAMIC_VALUES:
            shown = values_fn(d.column)
        vals = f" · valores: {', '.join(shown)}" if shown else ""
        req = (
            f" · solo con {', '.join(f'{k}={v}' for k, v in d.requires_filter.items())}"
            if d.requires_filter
            else ""
        )
        out.append(f"- {d.column}" + (f" · {syn}" if syn else "") + vals + req)
    out += [
        "",
        "### Industrias → Sub-CG (como las lentes; Industry / Industry Segment / Ind SOLO si el usuario dice «Industry segment» o «campo Industry»)",
    ]
    for e in L.industry_words:
        val = ", ".join(e.sub_cg) if isinstance(e.sub_cg, list) else e.sub_cg
        out.append(f"- {', '.join(e.words)} → Sub-CG {val}")
    from app.agents.consulta.v2.blocks import vocabulary_lines

    out += [
        "",
        "### Bloques Responsable (perimeter.block = el código; el sistema lo traduce a sus Sub-Ind como las lentes)",
    ]
    out += vocabulary_lines()
    out += ["", "### Perímetros del portal (lens solo para alertas; para datos, traduce a filters)"]
    out += [f"- {k}: {v}" for k, v in L.lenses.items()]
    out += ["", "### Clientes (alias → nombre Book1 se resuelve solo; escribe el alias del usuario)"]
    out.append(", ".join(L.entities["master_client_l1"]["aliases"]))
    out += ["", "### Temas sin fuente → intent sin_fuente"]
    out += [f"- {n.topic}: {', '.join(n.synonyms)}" for n in L.no_source]
    out += ["", "### Periodo cargado", L.time["note"]]
    return "\n".join(out)
