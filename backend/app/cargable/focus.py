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

from app.cargable import perimeter
from app.cargable.kpis import CATEGORY_LABELS, PREV_CATEGORY_COLS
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
    sort_rows,
)

# El perímetro —el nodo del árbol y los cinco filtros que se le acumulan— vive en `perimeter.py`, porque desde
# ADR-0050 es el mismo para todo el portal y no un invento de esta pantalla.
DETAIL_FILTERS = perimeter.DETAIL_FILTERS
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
            # El mismo reparto en el periodo anterior (estimado): permite decir de QUE se mueve el cargable sin
            # necesitar el corte anterior. La ausencia va aparte porque esta fuera de la base de horas disponibles.
            "prev_categories": {lab: r[f"prev_pct_{lab}"] for lab in PREV_CATEGORY_COLS.values()},
            "absence_pct": r["pct_absence"],
            "bench_fte": r["bench_fte"],
            **extra,
        }
    )


def _spread(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Deficit BRUTO frente a NETO del desglose: cuanto del problema tapan las filas que van por encima del objetivo.

    El neto es la cifra que se publica, pero esconde el tamano del trabajo: en el corte del 15/11 las unidades L3 por
    debajo suman -5.637 h y las de encima +1.816 h, asi que un tercio del deficit no se ve. Son dos cifras distintas y
    las dos importan: el neto dice como va Iberia, el bruto dice a cuanta gente hay que ir a ver.

    OJO: la suma de los deficit de las filas no tiene por que coincidir con el deficit del nodo, porque cada fila se
    compara con SU objetivo efectivo (el oficial solo existe para Iberia y para un servicio L3 sin filtrar, spec §2.3).
    Por eso se devuelven las dos y la pantalla las ensena por separado, nunca una como si fuera la otra.
    """
    vals = [r["deficit_hrs"] for r in rows if r.get("deficit_hrs") is not None]
    below = [v for v in vals if v < 0]
    above = [v for v in vals if v > 0]
    gross = sum(below)
    surplus = sum(above)
    return {
        "deficit_hrs": gross,
        "surplus_hrs": surplus,
        "net_hrs": gross + surplus,
        "offset_share": (min(-gross, surplus) / -gross) if gross < 0 else None,
        "rows_below": len(below),
        "rows_above": len(above),
        "rows_without_goal": len(rows) - len(vals),
    }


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
    details = perimeter.normalize(details)

    prefix, sub = perimeter.apply(load.fact, path, details)
    if sub.empty:
        raise UnknownNode(f"Sin filas para el perímetro: path={path!r}, filtros={details!r}")

    scope = perimeter.scope_for(prefix, details)
    node = _scoped(sub, load.goals, period, scope)
    node_fte = float(node["fte"]) if pd.notna(node["fte"]) else 0.0
    chips = perimeter.chips(prefix, details)

    # Cobertura: qué parte de Iberia estoy mirando. Nunca se presenta un recorte como si fuera el total.
    total_all = _scoped(load.fact, load.goals, period, "total")
    total_fte = float(total_all["fte"]) if pd.notna(total_all["fte"]) else 0.0

    def _rows_by(key: str) -> list[dict[str, Any]]:
        """El desglose del perimetro por ``key``, con la evidencia de cada fila. Mismo codigo para el desglose que se
        pide y para el escalafon que acompana a la ficha de una unidad: dos tablas que no pueden discrepar."""
        out: list[dict[str, Any]] = []
        if key == "org":
            depth = len(_split(prefix))
            for label, g, child_path, has_children in _children_org(sub, prefix, depth):
                child_scope = "l3" if depth == 0 and not any(v for v in details.values()) else "none"
                r = _scoped(g, load.goals, period, child_scope)
                out.append(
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
            col = sub[key]
            tagged = sub.assign(**{key: pd.Series(col, dtype=object).where(col.notna(), NO_DATA)})
            for value, g in tagged.groupby(key, sort=False):
                r = _scoped(g, load.goals, period, "none")
                out.append(
                    _row(
                        str(value),
                        r,
                        node_fte,
                        filter_key=key,
                        filter_value=str(value),
                        has_children=False,
                        evidence=_evidence(
                            g, r, load, period, chips + [{"key": key, "label": BREAKDOWNS[key], "value": str(value)}]
                        ),
                    )
                )
        return sort_rows(out, None if key == "org" else key)

    rows = _rows_by(by)
    # La ficha de una unidad: con las subunidades sola no se ve donde esta el problema, porque un servicio puede ir bien
    # en agregado y tener un escalafon entero por debajo. Asi que cuando se mira la organizacion, el Management Level
    # Group viaja al lado, calculado igual y con su propia evidencia.
    secondary = {"by": "level", "by_label": BREAKDOWNS["level"], "rows": _rows_by("level")} if by == "org" else None

    options = perimeter.options(load, period, path, details)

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
            "secondary": secondary,
            "options": options,
            # Con que comparar el reparto de horas de una fila: el mismo reparto en el total de Iberia. Sin referencia,
            # «S&U 6,3 %» no dice nada; con ella se ve que a Finance le sobra banquillo y a Supply Chain formacion.
            "reference": {
                "label": "Total Iberia",
                "chg": total_all["chg"],
                "categories": {lab: total_all[f"pct_{lab}"] for lab in CATEGORY_LABELS.values()},
                "absence_pct": total_all["pct_absence"],
                "bench_fte": total_all["bench_fte"],
            },
            "spread": _spread(rows),
            "rankings": {
                "order": list(RANKINGS),
                "labels": RANKING_LABELS,
                "top": rankings,
                "agree": len({tuple(v[:1]) for v in rankings.values() if v}) <= 1,
            },
        }
    )
