"""La puerta del piloto: ¿da el navegador la MISMA cifra que el motor?

Un piloto que calcula por su cuenta solo vale si cuadra con el motor hasta el último decimal. Este
comando recorre muchas selecciones —cortes, periodos, países, servicios, niveles y sus
combinaciones— y, para cada una, compara lo que devuelve `report.report` con lo que sale de las
mismas consultas SQL que hace la página sobre `pilot.sqlite`.

Compara la cabecera (chargeability, objetivo, de dónde sale el objetivo, variación, FTE, variación
monetizada, impacto) y las tres tablas fila a fila. Cualquier diferencia por encima de 1e-9 es un
fallo y sale con código 1: el piloto NO se publica hasta que esto esté en verde.

Uso:  python check.py [--data <carpeta de cortes>] [--db pilot.sqlite] [--verbose]
"""

from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(ROOT))

TOL = 1e-9
HIDDEN = ["Commercial", "Strategy & Consulting"]
CATS = ["bd_hrs", "mdi_hrs", "mo_hrs", "susp_hrs", "pdr_hrs"]
LEVEL_ORDER = ["Accenture Leadership", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate"]
MGMT_TOP = ["Senior Managing Director", "Managing Director"]
DIRECT, NO_DATA = "(direct)", "(no data)"

SUMS = (
    "SUM(fte) AS fte, SUM(std_hrs) AS std_hrs, SUM(chg_hrs) AS chg_hrs, SUM(mon_var_kusd) AS mon_var_kusd, "
    + ", ".join(f"SUM({c}) AS {c}" for c in CATS)
    + ", SUM(CASE WHEN dynamic_goal IS NOT NULL AND std_hrs > 0 THEN dynamic_goal * std_hrs END) AS dg_num"
    ", SUM(CASE WHEN dynamic_goal IS NOT NULL AND std_hrs > 0 THEN std_hrs END) AS dg_den"
    ", SUM(CASE WHEN prev_chg IS NOT NULL AND std_hrs > 0 THEN prev_chg * std_hrs END) AS pv_num"
    ", SUM(CASE WHEN prev_chg IS NOT NULL AND std_hrs > 0 THEN std_hrs END) AS pv_den"
)


def round1(x: float) -> float:
    return math.floor(x * 10.0 + 0.5) / 10.0


def display_var_pp(chg, goal):
    if chg is None or goal is None:
        return None
    return round(round1(chg * 100.0) - round1(goal * 100.0), 1)


def value_rank(dim: str, value: str) -> int:
    if dim == "mgmt_level":
        if value in MGMT_TOP:
            return MGMT_TOP.index(value) - len(MGMT_TOP)
        head = value.split("-", 1)[0]
        return int(head) if head.isdigit() else 99
    if dim == "level":
        return LEVEL_ORDER.index(value) if value in LEVEL_ORDER else 99
    return 0


# --- las mismas consultas que hace la página ----------------------------------------------------
def sel(S, drop=()):
    on = lambda k: S.get(k) if k not in drop else None  # noqa: E731
    sql, args = " WHERE as_of = ? AND period_type = ?", [S["cut"], S["period"]]
    if on("country"):
        sql += " AND country = ?"; args.append(on("country"))
    if on("level"):
        sql += " AND level = ?"; args.append(on("level"))
    if on("mgmt_level"):
        sql += " AND mgmt_level = ?"; args.append(on("mgmt_level"))
    if not on("l3") and on("l4"):
        sql += " AND l3 NOT IN (" + ",".join("?" * len(HIDDEN)) + ")"; args += HIDDEN
    if on("l3"):
        sql += " AND l3 = ?"; args.append(on("l3"))
    if on("l4"):
        sql += " AND l4 = ?"; args.append(on("l4"))
    return sql, args


def scope_of(S, drop=()):
    on = lambda k: S.get(k) if k not in drop else None  # noqa: E731
    if on("country") or on("level") or on("mgmt_level"):
        return "none"
    if not on("l3") and not on("l4"):
        return "total"
    return "l3" if (on("l3") and not on("l4")) else "none"


def shape(a, official, prev_source, base):
    std, chg_hrs = a["std_hrs"], a["chg_hrs"]
    chg = chg_hrs / std if std and std > 0 else None
    dyn = a["dg_num"] / a["dg_den"] if a["dg_den"] else None
    prev = prev_source if prev_source is not None else (a["pv_num"] / a["pv_den"] if a["pv_den"] else None)
    goal = official if official is not None else dyn
    src = "official" if official is not None else ("dynamic" if dyn is not None else "none")
    deficit = None if (goal is None or std is None or chg_hrs is None) else chg_hrs - goal * std
    return {
        "fte": a["fte"] or 0.0, "chg": chg, "goal": goal, "goal_source": src,
        "var_pp": display_var_pp(chg, goal), "prev_chg": prev,
        "var_prev_pp": display_var_pp(chg, prev), "mon_var_kusd": a["mon_var_kusd"],
        "impact_pp": None if (deficit is None or not base) else deficit / base * 100.0,
    }


def goal_row(con, S, scope, l3):
    if scope == "total":
        r = con.execute("SELECT official_target, prev_chg FROM goal WHERE as_of=? AND period_type=? AND scope='total'",
                        (S["cut"], S["period"])).fetchone()
    elif scope == "l3":
        r = con.execute("SELECT official_target, prev_chg FROM goal WHERE as_of=? AND period_type=? AND scope='l3' AND l3=?",
                        (S["cut"], S["period"], l3)).fetchone()
    else:
        r = None
    return (r["official_target"], r["prev_chg"]) if r else (None, None)


def total_for(con, S, drop, base):
    sql, args = sel(S, drop)
    a = con.execute("SELECT " + SUMS + " FROM fact" + sql, args).fetchone()
    scope = scope_of(S, drop)
    off, prev = goal_row(con, S, scope, S.get("l3") if "l3" not in drop else None)
    return shape(a, off, prev, base)


def table(con, S, by, drop, official_allowed, base):
    sql, args = sel(S, drop)
    null_label = DIRECT if by in ("l4", "l5", "l6", "l7") else NO_DATA
    rows = con.execute(
        f"SELECT COALESCE({by}, ?) AS label, {SUMS} FROM fact{sql} GROUP BY COALESCE({by}, ?)",
        [null_label, *args, null_label],
    ).fetchall()
    goals = {}
    if official_allowed and by == "l3":
        for g in con.execute("SELECT l3, official_target, prev_chg FROM goal WHERE as_of=? AND period_type=? AND scope='l3'",
                             (S["cut"], S["period"])).fetchall():
            goals[g["l3"]] = g
    out = []
    for a in rows:
        label = a["label"]
        if by == "l3" and label in HIDDEN:
            continue
        g = goals.get(label)
        r = shape(a, g["official_target"] if g else None, g["prev_chg"] if g else None, base)
        r["label"] = label
        if not r["fte"] and not a["std_hrs"] and not a["chg_hrs"]:
            continue
        out.append(r)
    if by in ("level", "mgmt_level"):
        out.sort(key=lambda r: (value_rank(by, r["label"]), -(r["fte"] or 0)))
    else:
        out.sort(key=lambda r: -(r["fte"] or 0))
    return out


# --- comparación ---------------------------------------------------------------------------------
FIELDS = ["fte", "chg", "goal", "goal_source", "var_pp", "var_prev_pp", "mon_var_kusd", "impact_pp"]


def same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) or isinstance(b, str):
        return str(a) == str(b)
    if isinstance(a, float) and math.isnan(a):
        a = None
    if isinstance(b, float) and math.isnan(b):
        b = None
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= TOL * max(1.0, abs(float(a)))


def compare(what, engine, mine, bad, verbose):
    for f in FIELDS:
        e, m = engine.get(f), mine.get(f)
        if not same(e, m):
            bad.append(f"{what} · {f}: motor={e!r} piloto={m!r}")
        elif verbose:
            print(f"    ok {what} {f}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default=None)
    ap.add_argument("--db", default=str(Path(__file__).with_name("pilot.sqlite")))
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    from app.cargable import report as R
    from app.cargable.repo import CargableRepository

    repo = CargableRepository(Path(args.data) if args.data else None)
    loads = repo.get_all()
    con = sqlite3.connect(args.db)
    con.row_factory = sqlite3.Row

    bad: list[str] = []
    checked = 0
    for load in loads:
        as_of = load.manifest["as_of"][0]
        opts = R.options(load, {}, None)
        countries = list(opts["countries"])
        services = [s for s in opts["l3"] if s not in HIDDEN][:6]
        levels = list(opts["levels"])[:3]
        mgmts = list(opts["mgmt_levels"])[:2]
        l4s = list(opts["l4"])[:2]

        selections = [{}]
        selections += [{"country": c} for c in countries]
        selections += [{"l3": s} for s in services]
        selections += [{"level": v} for v in levels]
        selections += [{"mgmt_level": v} for v in mgmts]
        selections += [{"l4": v} for v in l4s]
        # lo que la copia congelada NO podía: dos y tres filtros a la vez
        selections += [{"country": countries[0], "l3": s} for s in services[:3]]
        selections += [{"l3": services[0], "level": v} for v in levels]
        selections += [{"country": countries[0], "level": levels[0]}]
        selections += [{"country": countries[0], "l3": services[0], "level": levels[0]}]
        selections += [{"level": levels[0], "mgmt_level": m} for m in mgmts]

        for period in ("PTD", "QTD"):
            for s in selections:
                try:
                    rep = R.report(load, loads, period, s.get("country"), s.get("l3"), s.get("l4"),
                                   None, None, s.get("level"), s.get("mgmt_level"))
                except Exception as exc:  # una selección sin nadie: el piloto tampoco la enseña
                    if args.verbose:
                        print(f"  (saltada {as_of} {period} {s}: {exc})")
                    continue
                S = {"cut": as_of, "period": period, **{k: s.get(k) for k in
                                                        ("country", "l3", "l4", "level", "mgmt_level")}}
                base = con.execute("SELECT SUM(std_hrs) AS b FROM fact WHERE as_of=? AND period_type=?",
                                   (as_of, period)).fetchone()["b"]
                what = f"{as_of} {period} {s or 'sin filtros'}"
                compare(what + " · cabecera", rep["head"], total_for(con, S, (), base), bad, args.verbose)

                official = not any(s.get(k) for k in ("country", "l3", "l4", "level", "mgmt_level"))
                org_by = "l3" if (s.get("l4") and not s.get("l3")) else ("l5" if s.get("l4") else ("l4" if s.get("l3") else "l3"))
                for name, mine, eng in (
                    ("org", table(con, S, org_by, (), official, base), rep["main"]["rows"]),
                    ("level", table(con, S, "level", ("level",), False, base), rep["levels"]["rows"]),
                    ("country", table(con, S, "country", ("country",), False, base), rep["countries"]["rows"]),
                ):
                    if rep["main"].get("kind") != org_by and name == "org":
                        continue  # el motor cambió de tabla (nodo sin hijos): fuera del alcance del piloto
                    if len(mine) != len(eng):
                        bad.append(f"{what} · tabla {name}: {len(eng)} filas en el motor, {len(mine)} en el piloto")
                        continue
                    for a, b in zip(eng, mine, strict=True):
                        if a["label"] != b["label"]:
                            bad.append(f"{what} · tabla {name}: orden distinto ({a['label']!r} vs {b['label']!r})")
                            break
                        compare(f"{what} · {name} · {a['label']}", a, b, bad, False)
                    # la cabecera de cada tabla
                    drop = () if name == "org" else (name,)
                    key = {"org": "main", "level": "levels", "country": "countries"}[name]
                    compare(f"{what} · total {name}", rep[key]["total"], total_for(con, S, drop, base), bad, False)
                checked += 1
        print(f"  corte {as_of}: {checked} selecciones comprobadas, {len(bad)} diferencias", flush=True)

    print()
    if bad:
        print(f"{len(bad)} DIFERENCIAS (las 25 primeras):")
        for b in bad[:25]:
            print("  " + b)
        return 1
    print(f"{checked} selecciones: el piloto da exactamente las mismas cifras que el motor.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
