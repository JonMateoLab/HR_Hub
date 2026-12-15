"""Escribe la base de datos del piloto de Tile a partir de los cortes guardados.

Por qué existe: una copia congelada graba RESPUESTAS, así que solo contesta las preguntas que
alguien previó. Esto graba los DATOS —las hojas del fact, tal como las dejó la ingesta— y deja
que la página sume. Así cualquier combinación de filtros, y cualquiera de los cortes, tienen
respuesta sin que nadie la haya grabado antes.

Lo que NO hace: calcular. Ni una cifra se precalcula aquí. Las hojas salen del repositorio del
motor (`CargableRepository`), que es el mismo que lee la API, así que la página de Tile parte
exactamente de las filas de las que parte el portal. Lo único que se descarta son columnas que
nadie va a consultar (los `*_src` del Excel y los `*_prev` por categoría).

Uso:
    python build_db.py [--data <carpeta de cortes>] [--out pilot.sqlite]
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(ROOT))

# Las hojas: una fila por nodo hoja x periodo x corte. Lo que la página necesita para sumar.
FACT_COLS = [
    "l3", "l4", "l5", "l6", "l7", "node_path", "depth",
    "level", "country", "mgmt_level", "job_family", "industry",
    "period_type", "fte", "std_hrs", "chg_hrs", "prev_chg", "dynamic_goal",
    "mon_var_kusd", "absence_hrs", "bd_hrs", "mdi_hrs", "mo_hrs", "susp_hrs", "pdr_hrs",
]
# Los objetivos oficiales: solo existen por servicio (l3) y para el total de Iberia.
GOAL_COLS = ["period_type", "scope", "l3", "official_target", "prev_chg"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default=None, help="carpeta de cortes (por defecto, la del motor)")
    ap.add_argument("--out", default=str(Path(__file__).with_name("pilot.sqlite")))
    args = ap.parse_args()

    from app.cargable.repo import CargableRepository

    repo = CargableRepository(Path(args.data) if args.data else None)
    cuts = repo.cuts()
    if not cuts:
        print(f"no hay cortes guardados en {repo.root}", file=sys.stderr)
        return 2

    out = Path(args.out)
    if out.exists():
        out.unlink()
    con = sqlite3.connect(out)

    # `id INTEGER PRIMARY KEY` en cada tabla: Tile lo pide (compactar renumera los rowid implícitos).
    con.execute(
        "CREATE TABLE fact (id INTEGER PRIMARY KEY, as_of TEXT NOT NULL, "
        + ", ".join(
            f"{c} {'REAL' if c in ('fte','std_hrs','chg_hrs','prev_chg','dynamic_goal','mon_var_kusd','absence_hrs','bd_hrs','mdi_hrs','mo_hrs','susp_hrs','pdr_hrs') else ('INTEGER' if c == 'depth' else 'TEXT')}"
            for c in FACT_COLS
        )
        + ")"
    )
    con.execute(
        "CREATE TABLE goal (id INTEGER PRIMARY KEY, as_of TEXT NOT NULL, period_type TEXT, scope TEXT, "
        "l3 TEXT, official_target REAL, prev_chg REAL)"
    )
    con.execute("CREATE TABLE cut (id INTEGER PRIMARY KEY, as_of TEXT NOT NULL UNIQUE, load_id TEXT, source_file TEXT)")

    rows = 0
    for n, c in enumerate(cuts, 1):
        load = repo.get(c["load_id"])
        fact = load.fact.reindex(columns=FACT_COLS)
        fact.insert(0, "as_of", c["as_of"])
        fact.to_sql("fact", con, if_exists="append", index=False)

        goals = load.goals.reindex(columns=GOAL_COLS)
        goals.insert(0, "as_of", c["as_of"])
        goals.to_sql("goal", con, if_exists="append", index=False)

        con.execute(
            "INSERT INTO cut (as_of, load_id, source_file) VALUES (?, ?, ?)",
            (c["as_of"], c["load_id"], c.get("source_file")),
        )
        rows += len(fact)
        print(f"  {n}/{len(cuts)}  corte {c['as_of']}  {len(fact)} hojas, {len(goals)} objetivos", flush=True)

    # Un índice por cada forma en que la página corta. Sin ellos, Tile avisa de tablas grandes sin índice.
    con.execute("CREATE INDEX fact_cut ON fact (as_of, period_type)")
    con.execute("CREATE INDEX fact_org ON fact (as_of, period_type, l3, l4, l5, l6)")
    con.execute("CREATE INDEX fact_who ON fact (as_of, period_type, country, level, mgmt_level)")
    con.execute("CREATE INDEX goal_cut ON goal (as_of, period_type, scope)")
    con.commit()
    con.execute("VACUUM")
    con.close()

    mb = out.stat().st_size / 1_048_576
    print(f"\n{out}  —  {len(cuts)} cortes, {rows} filas, {mb:.1f} MB")
    if mb > 90:
        print("AVISO: el límite de Tile son 100 MB por tile", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
