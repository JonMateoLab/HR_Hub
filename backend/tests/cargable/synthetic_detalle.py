"""A tiny hand-made Detalle_Cargable pivot (no confidential data) with the same quirks as the real export:
87 columns, ``Total`` rows repeated at every blank depth, '-' placeholders, the fine columns (country, management level,
job family, industry) filled only for Leadership, a leaf without any goal, footers. Subtotals are computed from the leaves.

Leaves (PTD): fte / available hrs / chargeable hrs / monetized $K / dynamic goal / prev chg
  A>X Analyst              10 / 1000 / 900 / -1.0 / 0.88 / 0.85
  A>X Manager               5 /  500 / 350 / -2.0 / 0.70 / 0.75
  A>X Leadership Spain      1 /  100 /  50 / -0.5 / 0.60 / 0.50   (Managing Director, Consulting, Products)
  A>X Leadership Portugal   1 /  100 /  60 / -0.3 / 0.60 / 0.50   (same detail)
  A>Y Analyst               2 /  200 / 190 /  0.2 / (none) / 0.90
Totals: fte 19, std 1900, chg 1550, mon -3.6.  QTD: same FTE, hours x4, mon x3.
Official targets (only on service and root totals): A 0.85, root 0.86.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable

import numpy as np
import pandas as pd

from app.cargable.ingest import IDENTIFIERS, METRICS, PERIODS

DATE = dt.datetime(2026, 11, 15)
NAN = np.nan
N = None

# ids = [l3, l4, l5, l6, l7, level, country, mgmt_level, job_family, industry]
LEAVES = [
    (["A", "X", N, N, N, "Analyst", N, N, N, N], 10, 1000, 900, -1.0, 0.88, 0.85),
    (["A", "X", N, N, N, "Manager", N, N, N, N], 5, 500, 350, -2.0, 0.70, 0.75),
    (["A", "X", N, N, N, "Leadership", "Spain", "Managing Director", "Consulting", "Products"], 1, 100, 50, -0.5, 0.60, 0.50),
    (["A", "X", N, N, N, "Leadership", "Portugal", "Managing Director", "Consulting", "Products"], 1, 100, 60, -0.3, 0.60, 0.50),
    (["A", "Y", N, N, N, "Analyst", N, N, N, N], 2, 200, 190, 0.2, NAN, 0.90),
]


def header_rows() -> list[list]:
    r1 = [None] * (len(IDENTIFIERS) - 1) + ["Date Type"] + [p for p in PERIODS for _ in METRICS]
    r1 = r1[: len(IDENTIFIERS)] + [p for p in PERIODS for _ in METRICS]
    r2 = [h for h, _ in IDENTIFIERS] + [h for _ in PERIODS for h, _ in METRICS]
    r2 = [n.replace("Var Monetized Chg $ (000s)", "Var Monetized Chg $\n(000s)") for n in r2]
    return [r1, r2]


def metrics(fte, std, chg, mon, dyn=NAN, target=None, prev=NAN) -> list:
    """One block of metrics in source order; ``target=None`` is the '-' placeholder of the real file."""
    v = {
        "fte": fte, "curr_src": chg / std if std else NAN, "official_target": "-" if target is None else target,
        "var_target_src": "-" if target is None else NAN, "std_hrs": std, "prev_chg": prev, "var_prev_src": NAN,
        "chg_hrs": chg, "bd_pct_src": 0.0, "bd_prev": NAN, "bd_hrs": 0.0, "mdi_pct_src": 0.0, "mdi_prev": NAN,
        "mdi_hrs": 0.0, "mo_pct_src": 0.0, "mo_prev": NAN, "mo_hrs": 0.0, "absence_hrs": 0.0,
        # en el sintetico TODO el tiempo no cargable es S&U, asi que el reparto del periodo anterior se deduce de
        # ``prev``: lo que no era cargable era banquillo. Da algo con lo que contrastar ``prev_pct_S&U``.
        "susp_pct_src": (std - chg) / std if std else NAN, "susp_prev": NAN if prev is NAN or (isinstance(prev, float) and np.isnan(prev)) else 1 - prev,
        "susp_hrs": std - chg,
        "pdr_pct_src": 0.0, "pdr_prev": NAN, "pdr_hrs": 0.0, "dynamic_goal": dyn, "var_dyn_src": NAN, "mon_var_kusd": mon,
    }
    return [None if name is None else v[name] for _, name in METRICS]


def _aggregate(leaves: list, period: str, target=None) -> list:
    h, m = (1, 1) if period == "PTD" else (4, 3)
    fte = sum(lf[1] for lf in leaves)
    std = sum(lf[2] for lf in leaves) * h
    chg = sum(lf[3] for lf in leaves) * h
    mon = sum(lf[4] for lf in leaves) * m
    with_dyn = [lf for lf in leaves if not np.isnan(lf[5])]
    w = sum(lf[2] for lf in with_dyn)
    dyn = round(sum(lf[5] * lf[2] for lf in with_dyn) / w, 3) if w else NAN
    with_prev = [lf for lf in leaves if not np.isnan(lf[6])]
    wp = sum(lf[2] for lf in with_prev)
    prev = sum(lf[6] * lf[2] for lf in with_prev) / wp if wp else NAN
    return metrics(fte, std, chg, mon, dyn, target, prev)


def make_raw(*, corrupt_root: bool = False, date: dt.datetime = DATE, chg_scale: float = 1.0) -> pd.DataFrame:
    leaves = [(i, f, s, c * chg_scale, mon, d, p) for i, f, s, c, mon, d, p in LEAVES]
    rows = header_rows()

    def add(ids: list, pred: Callable[[list], bool], target=None) -> None:
        sel = [lf for lf in leaves if pred(lf[0])]
        ptd, qtd = _aggregate(sel, "PTD", target), _aggregate(sel, "QTD", target)
        if corrupt_root and ids[0] == "Total":
            ptd[0] += 1
        rows.append([date, *ids, *ptd, *qtd])

    for ids, *_ in leaves:  # every leaf itself ...
        add(ids, lambda x, ids=ids: x == ids)
    # ... and the Total rows the pivot repeats at deeper blank positions (the extractor must ignore all of them)
    sp = ["A", "X", N, N, N, "Leadership", "Spain", "Managing Director", "Consulting", "Products"]
    add(sp[:9] + ["Total"], lambda x: x == sp)
    add(sp[:8] + ["Total", N], lambda x: x == sp)
    add(sp[:7] + ["Total", N, N], lambda x: x == sp)
    add(["A", "X", N, N, N, "Leadership", "Total", N, N, N], lambda x: x[:6] == sp[:6] and x[5] == "Leadership")
    add(["A", "X", N, N, N, "Total", N, N, N, N], lambda x: x[:2] == ["A", "X"])
    add(["A", "X", N, N, "Total", N, N, N, N, N], lambda x: x[:2] == ["A", "X"])
    add(["A", "Y", N, N, N, "Total", N, N, N, N], lambda x: x[:2] == ["A", "Y"])
    add(["A", "Total", N, N, N, N, N, N, N, N], lambda x: x[0] == "A", target=0.85)
    add(["Total", N, N, N, N, N, N, N, N, N], lambda x: True, target=0.86)
    rows.append(["Selection Status:"] + [None] * (len(rows[0]) - 1))
    rows.append(["Date : 11/15/2026"] + [None] * (len(rows[0]) - 1))
    width = len(rows[0])
    return pd.DataFrame([r + [None] * (width - len(r)) for r in rows], dtype=object)
