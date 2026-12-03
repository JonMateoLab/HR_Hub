"""A synthetic flat «HC & Attrition» export (Country, Org 2-5, MLG, measures, «Total» marker rows, filter text) and its engine."""

from __future__ import annotations

from datetime import date

import pytest

from app.attrition import source
from app.attrition.engine import Attrition

LEVELS = ["Accenture Leadership", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate"]
MEASURES = [
    "Beginning FY HC", "End of Current Month HC", "Monthly HC growth", "Monthly HC growth %", "In Quarter HC growth", "In Quarter HC growth %",
    "Active Average Headcount 1M", "Active Average Headcount 3M", "Active Average Headcount 12M",
]  # fmt: skip
for _kind in ("Involuntary", "Voluntary", "Total"):
    for _w in ("1M", "3M", "12M"):
        MEASURES += [f"{_kind} Separations {_w}", f"{_kind} Attrition {_w}"]
FILTERS = "Filtros aplicados: \nFields Detailed es Country, Org 2, Org 3, Org 4, Org 5 o MLG\nDate el o después del 01/10/2026 y antes del 01/11/2026\nMarket Unit Location es SPP"

# country, org2, org3, org4, org5, level, begin, end, average headcount 12M, voluntary 12M, involuntary 12M
LEAVES = [
    ("Spain", "SPP", "Alpha", "Guild", "G1", "Analyst", 100, 98, 100, 10, 2),
    ("Spain", "SPP", "Alpha", "Guild", "G1", "Manager", 50, 50, 50, 2, 0),
    ("Spain", "SPP", "Alpha", None, None, "Analyst", 20, 20, 20, 4, 0),
    ("Spain", "SPP", "Beta", "Delta", None, "Analyst", 200, 205, 200, 40, 4),
    ("Spain", "SPP", "Commercial", "Sales", None, "Analyst", 100, 95, 100, 0, 4),  # a hidden unit
    (
        "Spain",
        "Technology",
        "Alpha",
        "Tech4",
        "T5",
        "Analyst",
        300,
        290,
        300,
        30,
        3,
    ),  # the name Alpha is also under SPP
    ("Portugal", "SPP", "Alpha", "Guild", "G1", "Analyst", 40, 38, 40, 8, 0),
    ("Portugal", "Technology", "Alpha", "Tech4", "T5", "Manager", 10, 10, 10, 1, 0),
]


def _measures(begin, end, avg, vol, inv):
    out = {
        "Beginning FY HC": begin, "End of Current Month HC": end, "Monthly HC growth": end - begin, "Monthly HC growth %": (end - begin) / (end - (end - begin)) if end - (end - begin) else 0,
        "In Quarter HC growth": end - begin, "In Quarter HC growth %": 0,
        "Active Average Headcount 1M": avg, "Active Average Headcount 3M": avg, "Active Average Headcount 12M": avg,
    }  # fmt: skip
    for w, months in (("1M", 1), ("3M", 3), ("12M", 12)):
        seps = {k: (round(n * months / 12) if months < 12 else n) for k, n in (("Voluntary", vol), ("Involuntary", inv))}
        seps["Total"] = seps["Voluntary"] + seps["Involuntary"]  # the total is the sum of the two, as in the file
        for kind, sep in seps.items():
            out[f"{kind} Separations {w}"] = sep or None  # blank when zero, like the file
            out[f"{kind} Attrition {w}"] = sep / avg * 12 / months if avg else 0
    return out


def sheet(avg_factor: float = 1.0, leaves=LEAVES) -> list[list]:
    """The flat sheet: the header, the leaves, the stored totals (country, Org 2, 3, 4, 5), the grand total, a blank row and the filter text.

    ``avg_factor`` makes the average headcount of a stored total a fraction of its leaves' (people move between units in the real file).
    """
    rows: list[list] = [["Country", "Org 2", "Org 3", "Org 4", "Org 5", "MLG", *MEASURES]]

    def emit(keys, m):
        rows.append([*[k or "" for k in keys], *[m[c] if m[c] is not None else "" for c in MEASURES]])

    def agg(sel, factor=1.0):
        s = [x for x in leaves if sel(x)]
        begin, end, avg = sum(x[6] for x in s), sum(x[7] for x in s), sum(x[8] for x in s) * factor
        return _measures(begin, end, avg, sum(x[9] for x in s), sum(x[10] for x in s))

    for x in leaves:
        emit(x[:6], _measures(*x[6:]))
    seen: set[tuple] = set()
    for x in leaves:
        c, path = x[0], x[1:5]
        for depth in range(0, 5):
            names = tuple(p for p in path[:depth])
            if None in names or (c, names) in seen:
                continue
            seen.add((c, names))
            m = agg(lambda y, c=c, names=names: y[0] == c and y[1 : 1 + len(names)] == names, avg_factor)
            if depth < 4:
                emit([c, *names, "Total", *([None] * (3 - depth)), None], m)
            else:
                emit([c, *names, "Total"], m)
    emit(["Total", None, None, None, None, None], agg(lambda y: True))
    rows.append([""] * (6 + len(MEASURES)))
    rows.append([FILTERS] + [""] * (5 + len(MEASURES)))
    return rows


@pytest.fixture()
def cube():
    return source.parse(sheet(), "synthetic")[0]


@pytest.fixture()
def eng(cube) -> Attrition:
    return Attrition(cube, date(2026, 10, 31))


@pytest.fixture(scope="session")
def real_eng():
    if not source.candidates():
        pytest.skip(f"No «HC & Attrition.xlsx» in {source.SOURCES_DIR}")
    from app.attrition.store import AttritionStore

    return AttritionStore().get()
