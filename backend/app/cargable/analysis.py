"""Análisis sobre los cortes ya publicados: lo que una sola foto no puede decir.

Las vistas del portal contestan «¿cómo va X en este corte?». Hay cuatro preguntas que no se pueden contestar así y que
en una reunión aparecen siempre:

1. **¿Esto es de siempre o es de hoy?** — ``chronicity``: la secuencia del gap de cada nodo en todos los cortes. Un nodo
   que lleva cinco cortes a −17 pp y otro que acaba de caer necesitan conversaciones distintas, y hoy se ven iguales.
2. **¿Hemos mejorado, o ha cambiado la composición?** — ``mix_vs_rate``: la variación de Iberia entre los dos últimos
   cortes, partida en lo que cada unidad ha mejorado (tasa) y en cómo se ha movido el peso entre unidades (mix).
3. **¿Qué esconde un agregado sano?** — ``misleading``: servicios cuyo total está en objetivo y que por dentro acumulan
   déficit. Es el caso que obliga a bajar al detalle, y hoy nadie lo señala.
4. **¿A quién reviso primero?** — ``priorities``: una sola lista ordenada, en lugar de tres rankings que no coinciden.

Y una quinta que no es una vista sino una cautela: ``volatility``, cuánto se mueve cada nodo por corte, para saber si una
alerta está por encima o por debajo de su propio ruido.

Reglas que este módulo respeta, como el resto del portal:

* **ninguna cifra se calcula aquí**: todo sale de ``kpis.aggregate`` + ``kpis.with_effective_goal``, igual que ``views``
  y ``focus``, de modo que un número de esta pantalla no puede discrepar del mismo número en otra (hay un test que lo
  contrasta contra ``views.by_service``);
* **las unidades ocultas no se nombran** (``views.hidden_units``), y lo que queda fuera de una lista se declara como
  resto, sin nombres;
* **nada se inventa**: un nodo sin objetivo no entra en los rankings de gap, y un nodo que no está en todos los cortes
  dice en cuántos está.

TRACE: spec §2.3, §2.4, §6
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np
import pandas as pd

from app.cargable import views
from app.cargable.ingest import NODE_SEP
from app.cargable.kpis import CATEGORY_LABELS, aggregate, with_effective_goal
from app.cargable.repo import StoredLoad

# Profundidad máxima de nodo analizada: 1 = servicio L3, 2 = su L4. Más abajo los nodos duplican a su padre y el ruido
# de una quincena los hace ilegibles (la misma razón por la que ``alerts.yaml`` corta en max_depth 2).
MAX_DEPTH = 2
# Un gap peor que esto cuenta como «por debajo» al medir cronicidad: es el umbral de REVISAR de ``alerts.yaml``.
BELOW_PP = 1.0
# Nodos con menos FTE que esto no se listan: con pocas personas un par de ausencias mueve la chargeability varios pp.
MIN_FTE = 30
# Un servicio con menos FTE que esto no se juzga por «lo que esconde»: su agregado no esconde nada relevante.
MIN_FTE_PARENT = 200
# Mínimo en pp para mencionar una categoría de tiempo no cargable como causa: el mismo de ``alerts.yaml``.
MIN_CATEGORY_DIFF_PP = 0.5


def _depth(path: str) -> int:
    return path.count(NODE_SEP) + 1


def by_node(load: StoredLoad, period: str, max_depth: int = MAX_DEPTH) -> pd.DataFrame:
    """Cada nodo del árbol hasta ``max_depth``, agregado como la SUMA DE SU SUBÁRBOL, con su objetivo efectivo.

    Es el primitivo que le faltaba al motor: ``aggregate(by=["node_path"])`` agrupa por el camino EXACTO de la hoja, que
    es solo la gente colgada de ese nodo (los «(directos)» de ``views.tree``), no el subárbol. Aquí cada hoja se cuenta
    una vez por cada antepasado, así que la clave de profundidad *d* suma todo lo que cuelga de ella.

    Contrastado contra ``views.by_service`` y ``views.tree``: misma cifra, mismo objetivo, misma procedencia.
    """
    f = load.fact[load.fact["period_type"] == period]
    parts = f["node_path"].str.split(NODE_SEP)
    frames = []
    for d in range(1, max_depth + 1):
        keep = parts.map(len) >= d
        if not keep.any():
            break
        frames.append(f.loc[keep].assign(node_path=parts[keep].map(lambda p, d=d: NODE_SEP.join(p[:d]))))
    if not frames:
        return pd.DataFrame()
    agg = with_effective_goal(aggregate(pd.concat(frames), period, ["node_path"]), load.goals, period, ["node_path"])
    agg = agg[~agg["node_path"].map(views.is_hidden_path)].copy()
    agg["depth"] = agg["node_path"].map(_depth)
    agg["deficit_hrs"] = agg["chg_hrs"] - agg["goal"] * agg["std_hrs"]
    return agg


def chg_by_node(load: StoredLoad, period: str, max_depth: int = MAX_DEPTH) -> pd.Series:
    """Solo la chargeability de cada nodo, por el camino corto: ``suma(Chg Hrs) / suma(Standard Available Hrs)``.

    Es la MISMA definicion que usa ``kpis.aggregate`` (hay un test que lo contrasta nodo a nodo contra ``by_node``), sin
    los objetivos, las categorias ni las medias ponderadas que ``aggregate`` calcula ademas. Existe porque ``volatility``
    necesita recorrer TODOS los cortes y solo mira esta cifra: por el camino largo costaria segundos y encarecer el
    calculo de las alertas, que es parte de los 32,6 s medidos del extracto al portal.
    """
    f = load.fact[load.fact["period_type"] == period]
    parts = f["node_path"].str.split(NODE_SEP)
    out: dict[str, float] = {}
    for d in range(1, max_depth + 1):
        keep = parts.map(len) >= d
        if not keep.any():
            break
        key = parts[keep].map(lambda p, d=d: NODE_SEP.join(p[:d]))
        g = f.loc[keep, ["chg_hrs", "std_hrs"]].groupby(key).sum(min_count=1)
        for path, r in g.iterrows():
            if pd.notna(r["std_hrs"]) and r["std_hrs"] > 0 and pd.notna(r["chg_hrs"]) and not views.is_hidden_path(str(path)):
                out[str(path)] = float(r["chg_hrs"] / r["std_hrs"])
    return pd.Series(out, dtype=float)


def _as_of(load: StoredLoad) -> str | None:
    return (load.manifest.get("as_of") or [None])[0]


def _ordered(loads: list[StoredLoad]) -> list[StoredLoad]:
    return sorted(loads, key=lambda load: _as_of(load) or "")


def _num(v: Any) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def _trend(seq: list[float | None]) -> dict[str, Any]:
    """Hacia dónde va el gap: compara la media de los dos primeros cortes con la de los dos últimos.

    No es una regresión ni una previsión: es la diferencia entre cómo empezó y cómo está, para no tratar igual a un nodo
    que lleva cinco cortes hundido y a uno que se está recuperando. ``None`` si no hay al menos tres cortes con cifra.
    """
    vals = [v for v in seq if v is not None]
    if len(vals) < 3:
        return {"change_pp": None, "label": None}
    change = float(np.mean(vals[-2:])) - float(np.mean(vals[:2]))
    label = "mejora" if change >= BELOW_PP else ("empeora" if change <= -BELOW_PP else "estable")
    return {"change_pp": change, "label": label}


def _noise(chgs: list[float | None]) -> dict[str, Any]:
    """Lo que ese nodo se mueve de un corte al siguiente: desviacion tipica de los saltos de chargeability, en pp.

    Con menos de tres cortes con cifra (dos saltos) no hay ruido que medir: ``None``. No valida ningun umbral —eso es una
    decision de negocio, duda abierta 4 de la especificacion— pero dice si el ultimo salto es excepcional para ESE nodo o
    es lo de siempre, que es justo lo que un umbral unico para todos no puede distinguir.
    """
    vals = [v * 100.0 for v in chgs if v is not None]
    if len(vals) < 3:
        return {"sigma_pp": None, "last_step_pp": None, "within_noise": None}
    steps = np.diff(vals)
    sigma = float(np.std(steps, ddof=1))
    last = float(steps[-1])
    return {"sigma_pp": sigma, "last_step_pp": last, "within_noise": abs(last) < sigma if sigma > 0 else None}


def chronicity(
    loads: list[StoredLoad],
    period: str,
    *,
    min_fte: float = MIN_FTE,
    max_depth: int = MAX_DEPTH,
    below_pp: float = BELOW_PP,
) -> dict[str, Any]:
    """El gap de cada nodo en TODOS los cortes, para separar lo crónico de lo puntual.

    Un nodo entra si en el último corte tiene al menos ``min_fte`` personas y objetivo. ``cuts_below`` cuenta los cortes
    con gap peor que ``below_pp``; ``chronic`` es estar por debajo en todos los cortes en los que aparece (mínimo tres),
    y ``new`` es haber caído solo en el último. La serie completa viaja en ``series``: la pantalla no resume lo que el
    lector puede leer.
    """
    views._check_period(period)
    if not loads:
        return {"period": period, "cuts": [], "rows": [], "summary": {}}
    ordered = _ordered(loads)
    cuts = [_as_of(load) for load in ordered]
    frames = {_as_of(load): by_node(load, period, max_depth).set_index("node_path") for load in ordered}
    last = frames[cuts[-1]]
    keep = last[(last["fte"] >= min_fte) & last["var_goal_pp"].notna()]

    rows: list[dict[str, Any]] = []
    for path, cur in keep.iterrows():
        seq: list[dict[str, Any]] = []
        for c in cuts:
            frame = frames[c]
            if path in frame.index:
                r = frame.loc[path]
                seq.append({"as_of": c, "var_pp": _num(r["var_goal_pp"]), "chg": _num(r["chg"]),
                            "goal": _num(r["goal"]), "deficit_hrs": _num(r["deficit_hrs"]), "fte": _num(r["fte"])})
            else:
                seq.append({"as_of": c, "var_pp": None, "chg": None, "goal": None, "deficit_hrs": None, "fte": None})
        vals = [p["var_pp"] for p in seq]
        present = [v for v in vals if v is not None]
        below = [v for v in present if v < -below_pp]
        rows.append(
            {
                "path": str(path),
                "label": str(path),
                "depth": int(cur["depth"]),
                "fte": _num(cur["fte"]),
                "chg": _num(cur["chg"]),
                "goal": _num(cur["goal"]),
                "goal_source": str(cur["goal_source"]),
                "var_pp": _num(cur["var_goal_pp"]),
                "deficit_hrs": _num(cur["deficit_hrs"]),
                "mon_var_kusd": _num(cur["mon_var_kusd"]),
                "cuts_present": len(present),
                "cuts_below": len(below),
                "worst_pp": min(present) if present else None,
                "mean_pp": float(np.mean(present)) if present else None,
                "chronic": len(present) >= 3 and len(below) == len(present),
                "new": (
                    len(present) >= 2
                    and vals[-1] is not None
                    and vals[-1] < -below_pp
                    and all(v is None or v >= -below_pp for v in vals[:-1])
                ),
                "trend": _trend(vals),
                "noise": _noise([p["chg"] for p in seq]),
                "series": seq,
            }
        )
    rows.sort(key=lambda r: (-r["cuts_below"], r["mean_pp"] if r["mean_pp"] is not None else 0.0))
    return {
        "period": period,
        "cuts": cuts,
        "below_pp": below_pp,
        "min_fte": min_fte,
        "rows": rows,
        "summary": {
            "nodes": len(rows),
            "chronic": sum(1 for r in rows if r["chronic"]),
            "new": sum(1 for r in rows if r["new"]),
            "improving": sum(1 for r in rows if r["trend"]["label"] == "mejora"),
            "worsening": sum(1 for r in rows if r["trend"]["label"] == "empeora"),
        },
    }


def mix_vs_rate(loads: list[StoredLoad], period: str, *, max_depth: int = 1) -> dict[str, Any]:
    """La variación de Iberia entre los dos últimos cortes, partida en TASA y MIX.

    ``chargeability = Σ wᵢ·rᵢ`` con ``wᵢ`` = peso en horas disponibles y ``rᵢ`` = cargable de la unidad. Entonces

        ``R₁ − R₀ = Σ w₁ᵢ·(r₁ᵢ − r₀ᵢ)   +   Σ (w₁ᵢ − w₀ᵢ)·r₀ᵢ``
                     └── TASA: cada unidad ─┘   └── MIX: se mueve el peso ─┘

    y la identidad es exacta sobre las unidades presentes en los dos cortes. Lo que no cuadra (unidades que entran o
    salen, y las que no se muestran) se devuelve aparte en ``residual_pp``, nunca repartido a escondidas: los tres
    términos suman la variación total, que se toma del total real y no de la suma de las partes.

    Importa porque «hemos subido 0,8 pp» puede significar dos cosas opuestas: que el trabajo ha mejorado, o que ha
    cambiado quién pesa en la media. Son conversaciones distintas y la cifra agregada no las distingue.
    """
    views._check_period(period)
    ordered = _ordered(loads)
    if len(ordered) < 2:
        return {"period": period, "available": False, "reason": "hacen falta dos cortes publicados"}
    prev, cur = ordered[-2], ordered[-1]

    def total(load: StoredLoad) -> pd.Series:
        return with_effective_goal(aggregate(load.fact, period), load.goals, period).iloc[0]

    t0, t1 = total(prev), total(cur)
    a0 = by_node(prev, period, max_depth).set_index("node_path")
    a1 = by_node(cur, period, max_depth).set_index("node_path")
    std0_all, std1_all = float(t0["std_hrs"]), float(t1["std_hrs"])

    rows: list[dict[str, Any]] = []
    rate_pp = mix_pp = 0.0
    for path in a1.index:
        if path not in a0.index or _depth(str(path)) != max_depth:
            continue
        r0, r1 = a0.loc[path], a1.loc[path]
        if pd.isna(r0["chg"]) or pd.isna(r1["chg"]) or not std0_all or not std1_all:
            continue
        w0, w1 = float(r0["std_hrs"]) / std0_all, float(r1["std_hrs"]) / std1_all
        c0, c1 = float(r0["chg"]), float(r1["chg"])
        rate = w1 * (c1 - c0) * 100.0
        mix = (w1 - w0) * c0 * 100.0
        rate_pp += rate
        mix_pp += mix
        rows.append(
            {
                "label": str(path),
                "rate_pp": rate,
                "mix_pp": mix,
                "total_pp": rate + mix,
                "chg": c1,
                "prev_chg": c0,
                "chg_change_pp": (c1 - c0) * 100.0,
                "weight": w1,
                "prev_weight": w0,
                "weight_change_pp": (w1 - w0) * 100.0,
                "fte": _num(r1["fte"]),
                "prev_fte": _num(r0["fte"]),
            }
        )
    change_pp = (float(t1["chg"]) - float(t0["chg"])) * 100.0
    rows.sort(key=lambda r: r["total_pp"])
    return {
        "period": period,
        "available": True,
        "as_of": _as_of(cur),
        "prev_as_of": _as_of(prev),
        "chg": _num(t1["chg"]),
        "prev_chg": _num(t0["chg"]),
        "change_pp": change_pp,
        "rate_pp": rate_pp,
        "mix_pp": mix_pp,
        "residual_pp": change_pp - rate_pp - mix_pp,
        "driver": "tasa" if abs(rate_pp) >= abs(mix_pp) else "mix",
        "rows": rows,
    }


def misleading(
    load: StoredLoad, period: str, *, min_fte: float = MIN_FTE_PARENT, min_child_fte: float = MIN_FTE
) -> dict[str, Any]:
    """Servicios cuyo agregado no deja ver lo que tienen dentro, ordenados por cuánto esconden.

    ``hidden_hrs`` es el déficit BRUTO de sus unidades hijas (solo las que van por debajo): las horas de trabajo que hay
    dentro, sin restarles las que otras hijas tienen de más. El agregado publica el neto, que es la cifra correcta para
    saber cómo va el servicio y la peor posible para saber a cuánta gente hay que ir a ver.
    """
    views._check_period(period)
    agg = by_node(load, period, MAX_DEPTH)
    if agg.empty:
        return {"period": period, "rows": []}
    rows: list[dict[str, Any]] = []
    for _, p in agg[(agg["depth"] == 1) & (agg["fte"] >= min_fte)].iterrows():
        kids = agg[(agg["depth"] == 2) & agg["node_path"].str.startswith(str(p["node_path"]) + NODE_SEP)]
        kids = kids[kids["deficit_hrs"].notna() & (kids["fte"] >= min_child_fte)]
        if kids.empty:
            continue
        below = kids[kids["deficit_hrs"] < 0]
        w = kids.nsmallest(1, "deficit_hrs").iloc[0]
        rows.append(
            {
                "label": str(p["node_path"]),
                "path": str(p["node_path"]),
                "fte": _num(p["fte"]),
                "chg": _num(p["chg"]),
                "goal": _num(p["goal"]),
                "goal_source": str(p["goal_source"]),
                "var_pp": _num(p["var_goal_pp"]),
                "deficit_hrs": _num(p["deficit_hrs"]),
                "looks_fine": bool(p["var_goal_pp"] > -BELOW_PP),
                "hidden_hrs": float(below["deficit_hrs"].sum()) if len(below) else 0.0,
                "children_below": int(len(below)),
                "children": int(len(kids)),
                "worst_child": {
                    "label": str(w["node_path"]).split(NODE_SEP)[-1],
                    "path": str(w["node_path"]),
                    "var_pp": _num(w["var_goal_pp"]),
                    "deficit_hrs": _num(w["deficit_hrs"]),
                    "fte": _num(w["fte"]),
                    "chg": _num(w["chg"]),
                    "goal": _num(w["goal"]),
                },
            }
        )
    rows.sort(key=lambda r: r["hidden_hrs"])
    return {"period": period, "as_of": _as_of(load), "min_fte": min_fte, "rows": rows}


def volatility(loads: list[StoredLoad], period: str, *, max_depth: int = MAX_DEPTH) -> dict[str, dict[str, Any]]:
    """Cuánto se mueve cada nodo de un corte al siguiente, en pp: su propio ruido.

    ``sigma_pp`` es la desviación típica de los saltos entre cortes consecutivos (hacen falta al menos tres cortes con
    cifra, o sea dos saltos). No valida ningún umbral —eso es una decisión de negocio, duda abierta 4 de la
    especificación— pero permite decir si una caída está por encima o por debajo de lo que ese nodo se mueve siempre.
    """
    ordered = _ordered(loads)
    if len(ordered) < 3:
        return {}
    series: dict[str, list[float]] = {}
    for load in ordered:
        for path, chg in chg_by_node(load, period, max_depth).items():
            series.setdefault(str(path), []).append(float(chg))
    out: dict[str, dict[str, Any]] = {}
    for path, vals in series.items():
        n = _noise(list(vals))  # misma forma y mismo criterio que el ruido que viaja en ``chronicity``
        if n["sigma_pp"] is None:
            continue
        out[path] = {**n, "cuts": len(vals)}
    return out


def priorities(
    loads: list[StoredLoad],
    period: str,
    *,
    top: int = 15,
    min_fte: float = MIN_FTE,
    precomputed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Una sola lista ordenada de a quién revisar primero, con la razón escrita al lado.

    Foco enseña honestamente que los tres rankings del gap (horas, pp, monetizada) no coinciden, y deja la decisión al
    lector. Esta lista la toma, y dice con qué criterio: **horas de déficit sostenidas**

        ``persistent_hrs = déficit en horas × (cortes por debajo / cortes en los que aparece)``

    una sola multiplicación, explicable en una frase: las horas que faltan, descontadas si el problema es de un corte
    suelto. No es un índice con pesos elegidos a dedo; el déficit crudo viaja al lado para poder discrepar del orden.
    """
    # ``precomputed`` es la cronicidad ya calculada (``analyse`` la tiene): recorrer los cinco cortes dos veces costaba
    # la mitad del precalentado para nada. Sin ella se calcula aquí, así que la función sigue sirviendo por su cuenta.
    ch = precomputed if precomputed is not None else chronicity(loads, period, min_fte=min_fte)
    ordered = _ordered(loads)
    cur = ordered[-1] if ordered else None
    agg = by_node(cur, period, MAX_DEPTH).set_index("node_path") if cur is not None else pd.DataFrame()
    ref = {lab: v["pct"] for lab, v in views.summary(cur, period)["categories"].items()} if cur is not None else {}

    rows: list[dict[str, Any]] = []
    for r in ch["rows"]:
        if r["deficit_hrs"] is None or r["deficit_hrs"] >= 0 or not r["cuts_present"]:
            continue
        share = r["cuts_below"] / r["cuts_present"]
        node = agg.loc[r["path"]] if r["path"] in agg.index else None
        cat = None
        if node is not None:
            diffs = {
                lab: (float(node[f"pct_{lab}"]) - ref.get(lab, 0.0)) * 100.0
                for lab in CATEGORY_LABELS.values()
                if pd.notna(node[f"pct_{lab}"])
            }
            lab = max(diffs, key=lambda k: diffs[k]) if diffs else None
            if lab is not None and diffs[lab] >= MIN_CATEGORY_DIFF_PP:
                cat = {"category": lab, "diff_pp": diffs[lab], "pct": float(node[f"pct_{lab}"]), "ref_pct": ref.get(lab)}
        rows.append(
            {
                **{
                    k: r[k]
                    for k in (
                        "path", "label", "depth", "fte", "chg", "goal", "goal_source", "var_pp", "deficit_hrs",
                        "mon_var_kusd", "cuts_present", "cuts_below", "chronic", "new", "trend",
                    )
                },
                "persistent_hrs": r["deficit_hrs"] * share,
                "cuts_below_share": share,
                "bench_fte": _num(node["bench_fte"]) if node is not None else None,
                "absence_pct": _num(node["pct_absence"]) if node is not None else None,
                "category": cat,
            }
        )
    rows.sort(key=lambda r: r["persistent_hrs"])
    return {
        "period": period,
        "as_of": _as_of(cur) if cur is not None else None,
        "criterion": "persistent_hrs",
        "criterion_label": "horas de déficit sostenidas (déficit × cortes por debajo ÷ cortes)",
        "rows": rows[:top],
        "total_nodes": len(rows),
    }


_CACHE: dict[tuple, dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


def analyse(loads: list[StoredLoad], period: str) -> dict[str, Any]:
    """Los cuatro análisis de un periodo sobre los cortes dados."""
    ordered = _ordered(loads)
    ch = chronicity(loads, period)
    return views.clean(
        {
            "period": period,
            "cuts": [_as_of(load) for load in ordered],
            "chronicity": ch,
            "mix": mix_vs_rate(loads, period),
            "misleading": misleading(ordered[-1], period) if ordered else {"rows": []},
            "priorities": priorities(loads, period, precomputed=ch),
        }
    )


def analyse_for(repo: Any, period: str) -> dict[str, Any]:
    """``analyse`` sobre todos los cortes publicados, calculado una vez y servido de memoria.

    Mismo patrón y mismas garantías que ``alerts.evaluate_for``: el resultado es función pura de los cortes, el periodo y
    el fichero de unidades ocultas, así que la clave son esos; un corte nuevo o editar el YAML da una clave nueva. El
    dict devuelto es COMPARTIDO: quien lo recibe no lo muta.
    """
    loads = repo.get_all()
    hidden_stamp = views.HIDDEN_UNITS_PATH.stat().st_mtime_ns if views.HIDDEN_UNITS_PATH.exists() else 0
    key = (str(repo.root), tuple(load.load_id for load in loads), period, hidden_stamp)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit is None:
            hit = _CACHE[key] = analyse(loads, period)
        return hit
