"""Foco: un perímetro acumulable (unidad + nivel + país + ...) con su desglose, sus tres medidas del gap y la evidencia.

Por qué existe: las vistas de `views.py` responden a "¿cómo va X?" una dimensión cada vez. El recorrido de una reunión es
otro: se parte del total, se elige una unidad, dentro de ella un nivel, dentro de él un país... y en cada paso hay que
poder preguntar "¿de dónde sale esta cifra?". Eso exige un perímetro que ACUMULA filtros (no que los sustituye) y que
viaja con su propia evidencia.

Ninguna cifra se calcula aquí: todas salen de ``kpis.aggregate`` + ``kpis.with_effective_goal``, igual que el resto del
portal, así que Foco y Resumen no pueden discrepar. Lo único que añade este módulo es:

* ``deficit_hrs`` = ``chg_hrs - goal * std_hrs``: el déficit NETO en horas frente al objetivo efectivo. Es una medida
  distinta del gap en pp y del impacto monetizado, y ordena las unidades de otra manera (spec §2.4 avisa de ello).
* ``evidence``: corte, fichero y sha256, filtros aplicados, numerador, denominador, fórmula, objetivo y su procedencia,
  y cuántas filas hoja del Excel se han sumado, con el rango de filas de origen.

Las tres medidas se devuelven siempre juntas (``rankings``) para que la pantalla pueda enseñar que NO coinciden: elegir
una u otra cambia a quién se revisa primero.

TRACE: spec §2.3, §2.4, §4, §5
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.cargable.kpis import CATEGORY_LABELS
from app.cargable.repo import StoredLoad
from app.cargable.views import (
    DIRECT,
    NO_DATA,
    SEP,
    UnknownNode,
    _check_period,
    _child_label,
    _scoped,
    _split,
    clean,
    hidden_units,
)

# Filtros de detalle que se pueden acumular sobre el nodo de organización.
DETAIL_FILTERS: dict[str, str] = {
    "level": "Nivel de gestión",
    "country": "País",
    "mgmt_level": "Management Level",
    "job_family": "Job Family Group",
    "industry": "Industria",
}
# Desgloses posibles: la organización (bajar un nivel del árbol) o cualquier filtro de detalle.
BREAKDOWNS: dict[str, str] = {"org": "Unidad organizativa", **DETAIL_FILTERS}

RANKINGS = ("deficit_hrs", "gap_pp", "mon_var_kusd")
RANKING_LABELS = {
    "deficit_hrs": "Déficit neto en horas",
    "gap_pp": "Gap en puntos porcentuales",
    "mon_var_kusd": "Variación monetizada",
}


def _deficit_hrs(row: pd.Series) -> float | None:
    """Horas que faltan (negativo) o sobran (positivo) para alcanzar el objetivo efectivo, al perímetro dado.

    ``chg_hrs - goal * std_hrs``. Sin objetivo no hay déficit que calcular: None (se muestra como pendiente).
    """
    goal, std, chg = row.get("goal"), row.get("std_hrs"), row.get("chg_hrs")
    if pd.isna(goal) or pd.isna(std) or pd.isna(chg) or float(std) <= 0:
        return None
    return float(chg) - float(goal) * float(std)


def _evidence(sub: pd.DataFrame, row: pd.Series, load: StoredLoad, period: str, filters: list[dict]) -> dict[str, Any]:
    """De dónde sale la cifra: corte, filtros, numerador, denominador, fórmula, objetivo y filas sumadas."""
    rows = sub[sub["period_type"] == period]
    src = rows["src_row"].dropna()
    goal_source = str(row.get("goal_source", "none"))
    return clean(
        {
            "formula": "cargable = suma(Chg Hrs) / suma(Standard Available Hrs)",
            "numerator": {"name": "Chg Hrs", "value": row.get("chg_hrs")},
            "denominator": {"name": "Standard Available Hrs", "value": row.get("std_hrs")},
            "result": row.get("chg"),
            "goal": {
                "value": row.get("goal"),
                "source": goal_source,
                "label": {
                    "official": "objetivo oficial del informe",
                    "dynamic": "objetivo dinámico (estimado, ponderado por horas)",
                    "none": "sin objetivo en la fuente",
                }.get(goal_source, goal_source),
            },
            "deficit": {
                "formula": "déficit en horas = suma(Chg Hrs) − objetivo × suma(Standard Available Hrs)",
                "value": _deficit_hrs(row),
            },
            "filters": filters,
            "rows": {
                "leaves": int(len(rows)),
                "excel_rows": [int(src.min()), int(src.max())] if len(src) else None,
                "source_file": load.manifest.get("source_file"),
                "sha256": load.manifest.get("sha256"),
            },
            "as_of": (load.manifest.get("as_of") or [None])[0],
            "period": period,
        }
    )


def _row(label: str, r: pd.Series, node_fte: float | None, **extra: Any) -> dict[str, Any]:
    fte = float(r["fte"]) if pd.notna(r["fte"]) else 0.0
    return clean(
        {
            "label": label,
            "fte": fte,
            "fte_share": (fte / node_fte) if node_fte else None,
            "std_hrs": r["std_hrs"],
            "chg_hrs": r["chg_hrs"],
            "chg": r["chg"],
            "goal": r["goal"],
            "goal_source": str(r["goal_source"]),
            "var_pp": r["var_goal_pp_display"],
            "var_pp_exact": r["var_goal_pp"],
            "deficit_hrs": _deficit_hrs(r),
            "mon_var_kusd": r["mon_var_kusd"],
            "prev_chg": r["prev_chg"],
            "prev_is_estimate": bool(r["prev_is_estimate"]),
            "var_prev_pp": r["var_prev_pp_display"],
            "var_prev_pp_exact": r["var_prev_pp"],
            "categories": {lab: r[f"pct_{lab}"] for lab in CATEGORY_LABELS.values()},
            **extra,
        }
    )


def _apply(fact: pd.DataFrame, path: str | None, details: dict[str, str | None]) -> tuple[str, pd.DataFrame]:
    """El perímetro: un nodo del árbol MÁS los filtros de detalle, todos a la vez."""
    prefix = SEP.join(_split(path))
    sub = fact
    if prefix:
        sub = sub[(sub["node_path"] == prefix) | sub["node_path"].str.startswith(prefix + SEP)]
    for key, value in details.items():
        if value is None:
            continue
        sub = sub[sub[key].isna()] if value == NO_DATA else sub[sub[key] == value]
    return prefix, sub


def _scope_for(prefix: str, details: dict[str, str | None]) -> str:
    """Dónde puede aplicar un objetivo OFICIAL: solo la raíz sin filtros, o un servicio L3 sin filtros (spec §2.3).

    En cuanto se filtra por país, nivel o cualquier detalle, el objetivo oficial deja de existir para ese recorte y se
    usa el dinámico, marcado como estimación. No se inventa un objetivo oficial para un subconjunto.
    """
    if any(v is not None for v in details.values()):
        return "none"
    depth = len(_split(prefix))
    return "total" if depth == 0 else ("l3" if depth == 1 else "none")


def _filter_chips(prefix: str, details: dict[str, str | None]) -> list[dict[str, Any]]:
    chips: list[dict[str, Any]] = []
    parts = _split(prefix)
    for i, part in enumerate(parts):
        chips.append(
            {
                "key": "path",
                "label": "Unidad" if i == 0 else f"Nivel {i + 3}",
                "value": part,
                "remove_to": SEP.join(parts[:i]),
            }
        )
    for key, label in DETAIL_FILTERS.items():
        if details.get(key) is not None:
            chips.append({"key": key, "label": label, "value": details[key], "remove_to": None})
    return chips


def _children_org(sub: pd.DataFrame, prefix: str, depth: int) -> list[tuple[str, pd.DataFrame, str, bool]]:
    labels = sub["node_path"].map(lambda p: _child_label(p, prefix))
    tagged = sub.assign(_child=labels)
    hidden = hidden_units() if depth == 0 else frozenset()
    out = []
    for label, g in tagged.groupby("_child", sort=False):
        if label in hidden:
            continue
        child_path = label if not prefix else (prefix if label == DIRECT else prefix + SEP + label)
        has_children = (
            False if label == DIRECT else bool(g["node_path"].str.startswith(child_path + SEP).any())
        )
        out.append((str(label), g, child_path, has_children))
    return out


def focus(
    load: StoredLoad,
    period: str,
    path: str | None = None,
    by: str = "org",
    details: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """Un perímetro con su desglose por ``by``, las tres medidas del gap y la evidencia de cada cifra."""
    _check_period(period)
    if by not in BREAKDOWNS:
        raise ValueError(f"by must be one of {sorted(BREAKDOWNS)}")
    details = {k: (details or {}).get(k) or None for k in DETAIL_FILTERS}

    prefix, sub = _apply(load.fact, path, details)
    if sub.empty:
        raise UnknownNode(f"Sin filas para el perímetro: path={path!r}, filtros={details!r}")

    scope = _scope_for(prefix, details)
    node = _scoped(sub, load.goals, period, scope)
    node_fte = float(node["fte"]) if pd.notna(node["fte"]) else 0.0
    chips = _filter_chips(prefix, details)

    # Cobertura: qué parte de Iberia estoy mirando. Nunca se presenta un recorte como si fuera el total.
    total_all = _scoped(load.fact, load.goals, period, "total")
    total_fte = float(total_all["fte"]) if pd.notna(total_all["fte"]) else 0.0

    rows: list[dict[str, Any]] = []
    if by == "org":
        depth = len(_split(prefix))
        for label, g, child_path, has_children in _children_org(sub, prefix, depth):
            child_scope = "l3" if depth == 0 and not any(v for v in details.values()) else "none"
            r = _scoped(g, load.goals, period, child_scope)
            rows.append(
                _row(
                    label,
                    r,
                    node_fte,
                    path=child_path,
                    has_children=has_children,
                    direct=label == DIRECT,
                    evidence=_evidence(g, r, load, period, chips + [{"key": "path", "label": "Unidad", "value": label}]),
                )
            )
    else:
        col = sub[by]
        tagged = sub.assign(**{by: pd.Series(col, dtype=object).where(col.notna(), NO_DATA)})
        for value, g in tagged.groupby(by, sort=False):
            r = _scoped(g, load.goals, period, "none")
            rows.append(
                _row(
                    str(value),
                    r,
                    node_fte,
                    filter_key=by,
                    filter_value=str(value),
                    has_children=False,
                    evidence=_evidence(
                        g, r, load, period, chips + [{"key": by, "label": BREAKDOWNS[by], "value": str(value)}]
                    ),
                )
            )

    rows.sort(key=lambda x: -(x["fte"] or 0))

    def _rank(metric: str) -> list[str]:
        key = "var_pp_exact" if metric == "gap_pp" else metric
        scored = [x for x in rows if x.get(key) is not None and not x.get("direct")]
        return [x["label"] for x in sorted(scored, key=lambda x: x[key])[:5]]

    rankings = {m: _rank(m) for m in RANKINGS}

    return clean(
        {
            "load_id": load.load_id,
            "period": period,
            "as_of": (load.manifest.get("as_of") or [None])[0],
            "path": prefix,
            "by": by,
            "by_label": BREAKDOWNS[by],
            "breakdowns": [{"key": k, "label": v} for k, v in BREAKDOWNS.items()],
            "filters": chips,
            "is_total": not chips,
            "coverage": {
                "fte": node_fte,
                "fte_total": total_fte,
                "share": (node_fte / total_fte) if total_fte else None,
                "scope_label": "Total Iberia" if not chips else " · ".join(c["value"] for c in chips),
            },
            "node": _row(
                prefix or "Total Iberia",
                node,
                total_fte,
                evidence=_evidence(sub, node, load, period, chips),
            ),
            "rows": rows,
            "rankings": {
                "order": list(RANKINGS),
                "labels": RANKING_LABELS,
                "top": rankings,
                "agree": len({tuple(v[:1]) for v in rankings.values() if v}) <= 1,
            },
        }
    )
