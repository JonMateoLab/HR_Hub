"""Detalle_Cargable_YYMMDD.xlsx -> validated long fact + goals + DQ report + manifest.

The export is a hierarchical pivot (Org Unit L3..L7 x Management Level Group x Country x Management Level x Job Family
Group x Industry) that repeats ``Total`` rows at every blank depth. A *leaf* is a row with no ``Total`` in ANY identifier
column and a real Org Unit L3 and Management Level Group: the finer columns (country, management level, job family,
industry) are only expanded for part of the population (today only Accenture Leadership), so they may be empty.
The leaves add up exactly to the root total in every cut (checked here), so no number is ever double counted.

CLI: ``uv run python -m app.cargable.ingest [--save] [file.xlsx ...]`` (no file = every cut found in the sources folder)

TRACE: spec §2, §3, §6
"""

from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.cargable.paths import find_detalles

ENGINE_VERSION = "0.2.0"

# Identifier columns, in source order: (source header, internal name)
IDENTIFIERS: list[tuple[str, str]] = [
    ("Date", "date"),
    ("Org Unit Level 3", "l3"),
    ("Org Unit Level 4", "l4"),
    ("Org Unit Level 5", "l5"),
    ("Org Unit Level 6", "l6"),
    ("Org Unit Level 7", "l7"),
    ("Management Level Group", "level"),
    ("Country/Territory", "country"),
    ("Management Level", "mgmt_level"),
    ("Job Family Group", "job_family"),
    ("Industry Level 1", "industry"),
]
ID_COLS = [i[1] for i in IDENTIFIERS]
ORG_COLS = ["l3", "l4", "l5", "l6", "l7"]
DETAIL_COLS = ["country", "mgmt_level", "job_family", "industry"]  # only expanded for part of the population
TOTAL = "Total"

# Orden de presentacion de los dos escalafones (ADR-0045). El extracto no trae ninguno: las filas llegan alfabeticas
# -y en el Management Level eso pone «10-Senior Analyst» antes que «5-Associate Director»-, y ordenadas por tamano no
# se leen como lo que son. De mas senior a menos, asi que arriba queda Senior MD y abajo el CL mas bajo.
LEVEL_ORDER: tuple[str, ...] = ("Accenture Leadership", "Senior Manager", "Manager", "Consultant", "Analyst",
                                "Associate")
# Los dos valores del Management Level que NO traen numero; el resto lo trae en el propio valor («11-Analyst» es el
# CL 11), asi que el orden sale del dato y un CL nuevo se coloca solo, sin tabla que mantener. Lo que no sea ninguna de
# las dos cosas -«(no data)» incluido- va al final. No hay ninguna tabla CL<->grupo escrita a mano: seria una
# clasificacion inventada, y el extracto no la trae.
MGMT_LEVEL_TOP: tuple[str, ...] = ("Senior Managing Director", "Managing Director")
ORDERED_DIMS: tuple[str, ...] = ("level", "mgmt_level")
_CL_RE = re.compile(r"^(\d{1,2})-")
_LAST = 99


def value_rank(dim: str, value: str) -> int:
    """Puesto de ``value`` en el escalafon de ``dim``. Lo desconocido va al final, nunca se descarta."""
    if dim == "mgmt_level":
        if value in MGMT_LEVEL_TOP:  # por delante de cualquier CL numerado
            return MGMT_LEVEL_TOP.index(value) - len(MGMT_LEVEL_TOP)
        m = _CL_RE.match(value)
        return int(m.group(1)) if m else _LAST
    if dim == "level":
        return LEVEL_ORDER.index(value) if value in LEVEL_ORDER else _LAST
    return 0  # una dimension sin escalafon no ordena por valor

# Metric columns of ONE period block, in source order: (source header, internal name or None = ignored)
METRICS: list[tuple[str, str | None]] = [
    ("FTE", "fte"),
    ("Curr Chg %", "curr_src"),
    ("Official Target %", "official_target"),
    ("Var Target Chg %", "var_target_src"),
    ("Standard Available Hrs", "std_hrs"),
    ("Prev Chg %", "prev_chg"),
    ("Var Prev Chg %", "var_prev_src"),
    ("∆", None),
    ("Chg Hrs", "chg_hrs"),
    ("Curr BD %", "bd_pct_src"),
    ("Prev BD %", "bd_prev"),
    ("Var Prev BD %", None),
    ("∆", None),
    ("BD Hrs", "bd_hrs"),
    ("Curr MD & I %", "mdi_pct_src"),
    ("Prev MD & I %", "mdi_prev"),
    ("Var Prev MD & I %", None),
    ("∆", None),
    ("MD & I Hrs", "mdi_hrs"),
    ("Curr M & O %", "mo_pct_src"),
    ("Prev M & O %", "mo_prev"),
    ("Var Prev M & O %", None),
    ("∆", None),
    ("M & O Hrs", "mo_hrs"),
    ("Absence and Non Std Hrs", "absence_hrs"),
    ("Curr Susp and Unassign %", "susp_pct_src"),
    ("Prev Susp and Unassign %", "susp_prev"),
    ("Var Prev Susp and Unassign %", None),
    ("∆", None),
    ("Susp and Unassign Hrs", "susp_hrs"),
    ("Curr Prof Dev and Recr %", "pdr_pct_src"),
    ("Prev Prof Dev and Recr %", "pdr_prev"),
    ("Var Prev Prof Dev and Recr %", None),
    ("∆", None),
    ("Prof Dev and Recr Hrs", "pdr_hrs"),
    ("Dynamic Chg Goal %", "dynamic_goal"),
    ("Var Dynamic Chg Goal %", "var_dyn_src"),
    ("Var Monetized Chg $ (000s)", "mon_var_kusd"),
]
PERIODS = ("PTD", "QTD")
METRIC_NAMES = [m[1] for m in METRICS if m[1]]
HOUR_CATEGORIES = ["bd_hrs", "mdi_hrs", "mo_hrs", "susp_hrs", "pdr_hrs"]  # absence is OUTSIDE the available-hours base
ADDITIVE = ["fte", "std_hrs", "chg_hrs", "mon_var_kusd"]
REL_TOL = 1e-6
N_COLS = len(ID_COLS) + len(METRICS) * len(PERIODS)


class SchemaError(ValueError):
    """The file does not look like Detalle_Cargable (header drift): never guess, stop."""


@dataclass
class CargableLoad:
    load_id: str
    fact: pd.DataFrame  # one row per leaf and period
    goals: pd.DataFrame  # official/dynamic goal reported on subtotal rows (service totals and root)
    dq: dict[str, Any]
    manifest: dict[str, Any]


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s)).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_detalle(path: Path) -> pd.DataFrame:
    """Raw sheet as an object frame (header rows included)."""
    return pd.read_excel(path, header=None, dtype=object)


def validate_header(raw: pd.DataFrame) -> None:
    if raw.shape[1] != N_COLS:
        raise SchemaError(f"expected {N_COLS} columns, found {raw.shape[1]}")
    groups = [_norm(v) for v in raw.iloc[0, len(ID_COLS) :]]
    if groups != [p for p in PERIODS for _ in METRICS]:
        raise SchemaError(f"row 1 must be PTD x{len(METRICS)} then QTD x{len(METRICS)}")
    names = [_norm(v) for v in raw.iloc[1]]
    if names[: len(ID_COLS)] != [i[0] for i in IDENTIFIERS]:
        raise SchemaError(f"identifier columns differ: {names[: len(ID_COLS)]}")
    for i, p in enumerate(PERIODS):
        block = names[len(ID_COLS) + i * len(METRICS) : len(ID_COLS) + (i + 1) * len(METRICS)]
        if block != [m[0] for m in METRICS]:
            diff = [(a, b) for a, b in zip(block, [m[0] for m in METRICS], strict=True) if a != b][:3]
            raise SchemaError(f"{p} metric columns differ, e.g. {diff}")


def _is_empty(v: Any) -> bool:
    return v is None or (isinstance(v, float) and np.isnan(v))


def tidy_rows(raw: pd.DataFrame) -> pd.DataFrame:
    """Wide frame with internal names; footer rows (non-date) dropped; '-' -> NaN; keeps the Excel row number."""
    validate_header(raw)
    cols = list(ID_COLS)
    for p in PERIODS:
        cols += [f"{p.lower()}_{m[1] or f'skip{i}'}" for i, m in enumerate(METRICS)]
    df = raw.iloc[2:].copy()
    df.columns = cols
    df["src_row"] = df.index + 1  # 0-based frame index -> Excel row number
    df = df[df["date"].apply(lambda v: hasattr(v, "year"))].reset_index(drop=True)
    df = df.drop(columns=[c for c in df.columns if "_skip" in c])
    for c in df.columns:
        if c.startswith(("ptd_", "qtd_")):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ID_COLS[1:]:
        # pandas 3 would turn None into NaN in a str column: keep object dtype so "empty" is always None
        vals = [None if _is_empty(v) else str(v).strip() for v in df[c]]
        df[c] = pd.Series(vals, index=df.index, dtype=object)
    return df


def is_leaf(df: pd.DataFrame) -> pd.Series:
    no_total = ~df[ID_COLS[1:]].apply(lambda col: col == TOTAL).any(axis=1)
    return no_total & df["l3"].notna() & df["level"].notna()


def _node_path(row: pd.Series) -> str:
    return " > ".join(v for v in (row[c] for c in ORG_COLS) if v)


def extract_fact(wide: pd.DataFrame, source_name: str = "") -> pd.DataFrame:
    leaves = wide[is_leaf(wide)].copy()
    leaves["node_path"] = leaves.apply(_node_path, axis=1)
    leaves["depth"] = leaves[ORG_COLS].notna().sum(axis=1)
    frames = []
    for p in PERIODS:
        pl = p.lower()
        part = leaves[["date", *ORG_COLS, "node_path", "depth", "level", *DETAIL_COLS, "src_row"]].copy()
        part["period_type"] = p
        for name in METRIC_NAMES:
            part[name] = leaves[f"{pl}_{name}"].to_numpy()
        part["src_file"] = source_name
        frames.append(part)
    fact = pd.concat(frames, ignore_index=True).rename(columns={"date": "as_of"})
    fact["as_of"] = pd.to_datetime(fact["as_of"]).dt.date.astype(str)
    # chargeability is ALWAYS recomputed from hours (identity verified on the real file, spec §2.5)
    fact["chg"] = fact["chg_hrs"] / fact["std_hrs"].where(fact["std_hrs"] > 0)
    keys = ["period_type", "node_path", "level", *DETAIL_COLS]
    return fact.sort_values(keys, na_position="first").reset_index(drop=True)


def extract_goals(wide: pd.DataFrame) -> pd.DataFrame:
    """Goals reported on subtotal rows: service totals (l3 real, l4=Total, nothing below) and the root (l3=Total)."""
    nothing_below = wide[["level", *DETAIL_COLS]].isna().all(axis=1)
    only_l3 = wide["l3"].notna() & (wide["l3"] != TOTAL) & (wide["l4"] == TOTAL) & nothing_below
    root = wide["l3"] == TOTAL
    sub = wide[only_l3 | root]
    out = []
    for p in PERIODS:
        pl = p.lower()
        g = pd.DataFrame(
            {
                "period_type": p,
                "scope": np.where(sub["l3"] == TOTAL, "total", "l3"),
                "l3": np.where(sub["l3"] == TOTAL, None, sub["l3"]),
                "fte": sub[f"{pl}_fte"],
                "std_hrs": sub[f"{pl}_std_hrs"],
                "chg_hrs": sub[f"{pl}_chg_hrs"],
                "official_target": sub[f"{pl}_official_target"],
                "dynamic_goal": sub[f"{pl}_dynamic_goal"],
                "prev_chg": sub[f"{pl}_prev_chg"],
                "mon_var_kusd": sub[f"{pl}_mon_var_kusd"],
                "curr_src": sub[f"{pl}_curr_src"],
                "src_row": sub["src_row"],
            }
        )
        out.append(g)
    goals = pd.concat(out, ignore_index=True)
    # a service total repeats on up to 4 rows (l4..l7 = Total); the real one carries FTE > 0
    goals = goals[(goals["fte"].fillna(0) > 0) | goals["scope"].eq("total") | goals["official_target"].notna()]
    goals = goals.dropna(subset=["official_target", "dynamic_goal"], how="all")
    # keep the REAL row of each repeated subtotal: the one with the most FTE (copies with 0 FTE carry no dynamic goal)
    goals = goals.sort_values("fte", ascending=False, na_position="last", kind="stable")
    return goals.drop_duplicates(["period_type", "scope", "l3"]).sort_index().reset_index(drop=True)


def _root(wide: pd.DataFrame, period: str) -> pd.Series:
    r = wide[wide["l3"] == TOTAL]
    if len(r) != 1:
        raise SchemaError(f"expected exactly one root Total row, found {len(r)}")
    row = r.iloc[0]
    pl = period.lower()
    return pd.Series({m: row[f"{pl}_{m}"] for m in METRIC_NAMES} | {"src_row": row["src_row"]})


def build_dq_report(wide: pd.DataFrame, fact: pd.DataFrame) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(cid: str, status: str, detail: str, **extra: Any) -> None:
        checks.append({"id": cid, "status": status, "detail": detail, **extra})

    dates = sorted(fact["as_of"].unique())
    add("single-date", "ok" if len(dates) == 1 else "fail", f"dates: {dates}")

    dup = int(fact.duplicated(["period_type", "node_path", "level", *DETAIL_COLS]).sum())
    add("duplicate-keys", "ok" if dup == 0 else "fail", f"{dup} duplicates by (period, node, level, country, detail)")

    for p in PERIODS:
        root = _root(wide, p)
        f = fact[fact["period_type"] == p]
        bad = []
        for m in ADDITIVE:
            s, t = float(f[m].sum()), float(root[m])
            if abs(s - t) > REL_TOL * max(1.0, abs(t)):
                bad.append(f"{m}: leaves={s:.4f} root={t:.4f}")
        add(f"leaf-sum-equals-root:{p}", "ok" if not bad else "fail",
            "the leaves add up to the root total in " + ", ".join(ADDITIVE) if not bad else "; ".join(bad))

    ok = fact["std_hrs"] > 0
    src_err = (fact["chg"] - fact["curr_src"]).abs()[ok]
    src_err_max = float(src_err.max()) if len(src_err) else 0.0
    add("chg-matches-source", "ok" if src_err_max < 1e-9 else "fail",
        f"Curr Chg % of the source = Chg Hrs / Std Hrs (max error {src_err_max:.1e})")

    ptd = fact[fact["period_type"] == "PTD"]
    tot_fte = float(ptd["fte"].sum())
    cov = {c: float(ptd.loc[ptd[c].notna(), "fte"].sum() / tot_fte) if tot_fte else 0.0 for c in DETAIL_COLS}
    full = all(v >= 0.9999 for v in cov.values())
    add("detail-coverage", "ok" if full else "warn",
        "FTE with the field filled in: " + ", ".join(f"{c} {v:.1%}" for c, v in cov.items())
        + ("" if full else " (the rest only goes down to management level)"), coverage=cov)

    has_chg = fact["chg"].notna()
    no_goal = has_chg & fact["dynamic_goal"].isna() & fact["official_target"].isna()
    for p in PERIODS:
        n = fact[no_goal & (fact["period_type"] == p)]
        add(f"no-goal:{p}", "ok" if n.empty else "warn",
            f"{len(n)} leaves with chargeability and no target (shown as 'No target'), {n['fte'].sum():.1f} FTE",
            rows=int(len(n)), fte=float(n["fte"].sum()))

    ghost = fact[(fact["period_type"] == "QTD") & (fact["fte"].fillna(0) == 0) & (fact["chg_hrs"].fillna(0) > 0)]
    units = sorted(ghost["l3"].dropna().unique().tolist())
    add("qtd-hours-without-fte", "ok" if ghost.empty else "warn",
        f"{len(ghost)} QTD leaves with chargeable hours and 0 FTE; L3 units: {units}", units=units)
    only_total = wide[(wide["l3"].notna()) & (wide["l3"] != TOTAL) & (wide["l4"] == TOTAL)
                      & wide[["level", *DETAIL_COLS]].isna().all(axis=1)]
    sub_ghost = only_total[(only_total["qtd_fte"].fillna(0) == 0) & only_total["qtd_curr_src"].notna()]
    sub_units = sorted(sub_ghost["l3"].unique().tolist())
    add("qtd-chargeability-without-fte", "ok" if not sub_units else "warn",
        f"units with QTD chargeability and 0 FTE in their total: {sub_units}", units=sub_units)

    for p in PERIODS:
        root = _root(wide, p)
        f = fact[(fact["period_type"] == p) & (fact["std_hrs"] > 0)]
        ratio = (f[["chg_hrs", *HOUR_CATEGORIES]].sum(axis=1) / f["std_hrs"])
        over = int((ratio > 1.0001).sum())
        root_ratio = float(root[["chg_hrs", *HOUR_CATEGORIES]].sum() / root["std_hrs"])
        add(f"category-overflow:{p}", "ok" if over == 0 else "warn",
            f"chargeable + BD + MD&I + M&O + S&U + PD&R = {root_ratio:.4f} of the available hours in the total; "
            f"{over} of {len(f)} leaves exceed 1.0001 (max {float(ratio.max()):.3f})",
            root_ratio=root_ratio, rows_over=over)

    order = {"fail": 0, "warn": 1, "ok": 2}
    summary = {s: sum(1 for c in checks if c["status"] == s) for s in order}
    return {"summary": summary, "checks": sorted(checks, key=lambda c: (order[c["status"]], c["id"]))}


HEADER_ROWS = 2  # the export carries a title band and a row of column names before the data


def reconciliation(raw: pd.DataFrame, wide: pd.DataFrame, leaves: pd.DataFrame) -> dict[str, Any]:
    """From the raw sheet down to the published population, saying what each exclusion takes out.

    The counts come BEFORE the exclusions, and every step prints both what it removed and what survived, so the published
    figure can be reached from the raw file without a leap of faith. The last line is checked against the sheet's **own**
    total row, which the engine never uses as a figure (it only reads subtotal rows for the official targets).

    Nothing here is a filter the portal applies later: the hidden units, `drop_empty` and the screen filters all act on
    the published population, never on this chain.
    """
    body = max(len(raw) - HEADER_ROWS, 0)
    undated = body - len(wide)  # footer rows of the export («Selection Status: …») and blank lines: they carry no date
    is_total = wide[ID_COLS[1:]].apply(lambda col: col == TOTAL).any(axis=1)
    rest = wide[~is_total]
    incomplete = rest["l3"].isna() | rest["level"].isna()
    steps = [
        {"id": "sheet", "label": "Rows in the sheet", "removed": None, "rows": int(len(raw))},
        {"id": "header", "label": "Header rows", "removed": HEADER_ROWS, "rows": int(body)},
        {"id": "undated", "label": "Footer and blank rows with no date", "removed": int(undated), "rows": int(len(wide))},
        {"id": "subtotal", "label": "Subtotal rows of the pivot (any «Total»)", "removed": int(is_total.sum()), "rows": int(len(rest))},
        {"id": "incomplete", "label": "Rows with no Org Unit L3 or no management level", "removed": int(incomplete.sum()), "rows": int(len(leaves))},
    ]
    periods = []
    for p in PERIODS:
        published = float(leaves[f"{p.lower()}_fte"].sum())
        source_total = float(_root(wide, p)["fte"])
        periods.append(
            {"period": p, "published_fte": published, "source_total_fte": source_total, "diff_fte": published - source_total}
        )
    return {"steps": steps, "leaves": int(len(leaves)), "periods": periods}


def build_load(raw: pd.DataFrame, sha256: str, source_name: str) -> CargableLoad:
    """Pure part of ingestion (no file IO)."""
    wide = tidy_rows(raw)
    fact = extract_fact(wide, source_name)
    recon = reconciliation(raw, wide, wide[is_leaf(wide)])
    goals = extract_goals(wide)
    dq = build_dq_report(wide, fact)
    manifest = {
        "load_id": sha256[:12],
        "source_file": source_name,
        "sha256": sha256,
        "as_of": sorted(fact["as_of"].unique().tolist()),
        "rows_source": int(len(wide)),
        "rows_fact": int(len(fact)),
        "leaf_nodes": int(fact["node_path"].nunique()),
        "reconciliation": recon,
        "dq_summary": dq["summary"],
        "engine_version": ENGINE_VERSION,
    }
    return CargableLoad(sha256[:12], fact, goals, dq, manifest)


def ingest_detalle(path: Path) -> CargableLoad:
    return build_load(read_detalle(path), sha256_file(path), path.name)


def _print_load(load: CargableLoad, verbose: bool) -> None:
    m = load.manifest
    print(f"load {m['load_id']} as_of={m['as_of']} source={m['rows_source']} rows -> facts={m['rows_fact']} "
          f"nodes={m['leaf_nodes']} DQ={load.dq['summary']}")
    if verbose:
        for c in load.dq["checks"]:
            print(f"  [{c['status']:<4}] {c['id']}: {c['detail']}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    save = "--save" in argv
    paths = [Path(a) for a in argv if a != "--save"] or find_detalles()
    if not paths:
        print("No Detalle_Cargable*.xlsx found (set CARGABLE_SOURCES_DIR)")
        return 2
    failed = 0
    repo = None
    if save:
        from app.cargable.repo import CargableRepository

        repo = CargableRepository()
    for path in paths:
        load = ingest_detalle(path)
        _print_load(load, verbose=len(paths) == 1)
        if load.dq["summary"]["fail"]:
            failed += 1
            print(f"  DQ has failures: {path.name} NOT saved" if save else f"  DQ has failures: {path.name}")
        elif repo is not None:
            repo.save_load(load)
    if repo is not None:
        print(f"saved to {repo.root} (current: {repo.current_load_id()})")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
