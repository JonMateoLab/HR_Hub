"""YTD: el ejercicio en curso, encadenado a partir de los cortes guardados (ADR-0052).

El extracto trae DOS bloques de columnas, PTD y QTD, y ninguno es el ano fiscal. El YTD de aqui se construye con las
horas que ya estan guardadas: el QTD del ultimo corte de cada trimestre YA CERRADO del ejercicio, mas el QTD del corte
que se esta mirando. Sumar horas y volver a dividir es exactamente lo que hace el motor con cualquier agregado
(``chg = sum(chg_hrs) / sum(std_hrs)``), asi que el YTD no estrena aritmetica: estrena perimetro temporal.

Lo que NO se acumula:

* el **FTE**, que es la foto de personas del corte y no una cantidad de periodo: manda el del corte que se mira (una
  hoja que solo existia en un trimestre anterior aporta sus horas y cero personas);
* el **periodo anterior**, que seria el YTD del ejercicio pasado y no esta en ningun corte: se queda vacio.

El objetivo si se encadena, ponderado por horas disponibles, que es como se pondera todo lo demas.

Dos avisos viajan con la cifra (``basis``) y la pantalla tiene que decirlos: de que cortes sale, y si a algun trimestre
cerrado le falta su cierre -entonces el YTD va corto y hay que decirlo, no disimularlo-.

El ejercicio de Accenture empieza en SEPTIEMBRE: FY27 = sep-2026 a ago-2027, Q1 = sep-nov. Mientras solo haya cortes
del primer trimestre, el YTD es el QTD y sale identico, que es justo lo que tiene que pasar.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from app.cargable.kpis import SUM_COLS
from app.cargable.repo import StoredLoad

PERIOD = "YTD"
SOURCE_PERIOD = "QTD"  # el bloque del extracto con el que se encadena: el trimestre acumulado
FY_FIRST_MONTH = 9  # el ejercicio empieza en septiembre
# La identidad de una hoja: el camino en el arbol y los campos finos. Dos cortes hablan de la misma hoja cuando
# coinciden en todo esto (el numero de fila del Excel no vale: cambia de un fichero a otro).
LEAF_KEYS = ["l3", "l4", "l5", "l6", "l7", "node_path", "depth", "level", "country", "mgmt_level", "job_family",
             "industry"]
GOAL_KEYS = ["scope", "l3"]
WEIGHTED = ["dynamic_goal", "official_target"]  # lo que se pondera por horas disponibles en vez de sumarse


def fiscal_year_quarter(day: date) -> tuple[int, int]:
    """Ejercicio y trimestre de una fecha. Septiembre de 2026 es FY27 Q1."""
    fy = day.year + 1 if day.month >= FY_FIRST_MONTH else day.year
    return fy, (day.month - FY_FIRST_MONTH) % 12 // 3 + 1


def quarter_end(fy: int, q: int) -> date:
    """Ultimo dia del trimestre ``q`` del ejercicio ``fy`` (el Q1 de FY27 acaba el 30-nov-2026)."""
    month = (FY_FIRST_MONTH - 1 + q * 3 - 1) % 12 + 1
    year = fy - 1 if month >= FY_FIRST_MONTH else fy
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def as_of(load: StoredLoad) -> date:
    """Fecha del corte."""
    v = load.manifest.get("as_of")
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    if v is None and not load.fact.empty:
        v = load.fact["as_of"].iloc[0]
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def parts(load: StoredLoad, loads: list[StoredLoad]) -> tuple[list[StoredLoad], list[int]]:
    """Los cortes cuyos QTD encadenados son el YTD de ``load``, y los trimestres cerrados a los que les falta el cierre.

    De cada trimestre ya cerrado se coge SU ULTIMO corte, que es el que lleva el trimestre entero acumulado; del
    trimestre en curso, el corte que se esta mirando. Un trimestre cerrado cuyo ultimo corte no llega a su ultimo dia
    -o que no tiene ninguno- deja el YTD corto: se devuelve en la lista de faltas.
    """
    fy, q = fiscal_year_quarter(as_of(load))
    chain: list[StoredLoad] = []
    missing: list[int] = []
    for earlier in range(1, q):
        same = [x for x in loads if fiscal_year_quarter(as_of(x)) == (fy, earlier)]
        if not same:
            missing.append(earlier)
            continue
        last = max(same, key=as_of)
        chain.append(last)
        if as_of(last) < quarter_end(fy, earlier):
            missing.append(earlier)
    return [*chain, load], missing


def _prepared(frame: pd.DataFrame, keys: list[str], *, last: bool) -> pd.DataFrame:
    """Un bloque QTD listo para sumarse: sin el FTE de los cortes que no son el ultimo, y con los numeradores de lo que
    se pondera ya multiplicados por sus horas."""
    d = frame.copy()
    if not last:
        d["fte"] = 0.0  # el FTE no se acumula: es la foto de personas del corte que se mira
    for col in WEIGHTED:
        d[f"num_{col}"] = d[col] * d["std_hrs"] if col in d.columns else np.nan
        d[f"w_{col}"] = d["std_hrs"].where(d[col].notna()) if col in d.columns else np.nan
    extra = [f"{p}_{c}" for c in WEIGHTED for p in ("num", "w")]
    return d[[*keys, *[c for c in SUM_COLS if c in d.columns], *extra]]


def _combined(frames: list[pd.DataFrame], keys: list[str], template: pd.DataFrame, when: date) -> pd.DataFrame:
    """Suma fila a fila los bloques ya preparados y rehace lo que se calcula en vez de sumarse."""
    all_ = pd.concat(frames, ignore_index=True)
    extra = [f"{p}_{c}" for c in WEIGHTED for p in ("num", "w")]
    cols = [c for c in SUM_COLS if c in all_.columns]
    out = all_.groupby(keys, dropna=False)[[*cols, *extra]].sum(min_count=1).reset_index()
    for col in WEIGHTED:
        w = out.pop(f"w_{col}")
        out[col] = out.pop(f"num_{col}") / w.where(w > 0)
    kept = {c: out[c] for c in out.columns if c in template.columns}
    out = pd.DataFrame(kept).reindex(columns=list(template.columns))  # lo que aqui no aplica queda vacio
    out["period_type"] = PERIOD
    if "as_of" in out.columns:
        out["as_of"] = str(when)
    out["prev_chg"] = np.nan  # el periodo anterior seria el YTD del ejercicio pasado: no esta en ningun corte
    if "chg" in template.columns:
        out["chg"] = out["chg_hrs"] / out["std_hrs"].where(out["std_hrs"] > 0)
    return out


def chain(load: StoredLoad, loads: list[StoredLoad]) -> tuple[StoredLoad, dict[str, Any]]:
    """``load`` con un bloque YTD anadido a sus hojas y a sus objetivos, y de donde sale esa cifra."""
    chosen, missing = parts(load, loads)
    when = as_of(load)
    fact = [_prepared(x.fact[x.fact["period_type"] == SOURCE_PERIOD], LEAF_KEYS, last=x is chosen[-1]) for x in chosen]
    goals = [_prepared(x.goals[x.goals["period_type"] == SOURCE_PERIOD], GOAL_KEYS, last=x is chosen[-1]) for x in chosen]
    return (
        replace(
            load,
            fact=pd.concat([load.fact, _combined(fact, LEAF_KEYS, load.fact, when)], ignore_index=True),
            goals=pd.concat([load.goals, _combined(goals, GOAL_KEYS, load.goals, when)], ignore_index=True),
        ),
        {
            "period": PERIOD,
            "fiscal_year": fiscal_year_quarter(when)[0],
            "chained_from": [str(as_of(x)) for x in chosen],
            "complete": not missing,
            "note": _note(chosen, missing, fiscal_year_quarter(when)),
        },
    )


def prepare(load: StoredLoad, loads: list[StoredLoad], period: str) -> tuple[StoredLoad, list[StoredLoad], dict[str, Any] | None]:
    """Lo que una ruta con periodo necesita: tal cual para PTD y QTD, y con el bloque YTD puesto -en el corte y en toda
    la serie, que la tendencia tambien se lee en YTD- cuando se pide el ejercicio."""
    if period != PERIOD:
        return load, loads, None
    out, basis = chain(load, loads)
    series = [out if x.load_id == load.load_id else chain(x, loads)[0] for x in loads]
    return out, series, basis


def _note(chosen: list[StoredLoad], missing: list[int], fy_q: tuple[int, int]) -> str:
    fy, q = fy_q
    cuts = ", ".join(str(as_of(x)) for x in chosen)
    text = (
        f"FY{fy % 100} starts in September, so in Q{q} the year to date is the quarter to date: these are the QTD figures."
        if len(chosen) == 1
        else f"Chained by this portal from the quarter closes of FY{fy % 100} and the current cut ({cuts})."
    )
    if missing:
        names = ", ".join(f"Q{m}" for m in missing)
        plural = len(missing) > 1
        text += f" {names} {'have' if plural else 'has'} no closing cut stored, so the year to date is short by those hours."
    return text
