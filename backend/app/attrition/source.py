"""Reads «HC & Attrition.xlsx», the flat export of the BI tool, kept in the usual folder next to the repo folder.

One sheet, one row per combination of Country, Org 2, Org 3, Org 4, Org 5 and MLG (management level group), then the measures. A
cell with «Total» marks an aggregate row: ``Country=Spain, Org 2=SPP, Org 3=Total`` is the total of SPP in Spain, ``Org 5 = Total``
is the total of an Org 4, and so on. Two kinds of rows are kept:

* **nodes** - the stored totals of a unit (all its levels): the country, then Org 2, Org 3, Org 4 and Org 5 inside it. They carry
  the average headcount of the unit, which is what the rates need;
* **leaves** - the finest rows (a unit and one level group, no «Total»), the only ones with a level. Headcount and separations of
  the leaves add up to the nodes exactly (checked in Methodology); the average headcount does not (people move between units).

The period is read from the filter text the tool prints under the data («Date el o después del 01/10/2026 y antes del 01/11/2026»
= Oct 2026); if there is none, from the name of the file («HC & Attrition 31st Oct FY27.xlsx»). No history: the folder holds the
latest export and the portal reads the most recently saved one. An export the tool cut short («Exported data exceeded the allowed
volume») is refused with the reason. The sheet holds organisation names, never people. Override the folder with
ATTRITION_SOURCES_DIR. The reduced tables are cached in ``data/attrition-cache`` until the file changes.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from app.paths import DATA_DIR, REPO_ROOT

SOURCES_DIR = Path(os.environ.get("ATTRITION_SOURCES_DIR", REPO_ROOT.parent))
CACHE_DIR = DATA_DIR / "attrition-cache"
NAME_RE = re.compile(r"hc\s*&\s*attrition", re.IGNORECASE)
DATE_RE = re.compile(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s+([A-Za-z]{3})[A-Za-z]*\s+FY\s*(\d{2})", re.IGNORECASE)
FILTER_DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
MONTHS = {
    "jan": 1, "ene": 1, "feb": 2, "mar": 3, "apr": 4, "abr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "ago": 8,
    "sep": 9, "set": 9, "oct": 10, "nov": 11, "dec": 12, "dic": 12,
}  # fmt: skip
KEYS = ("Country", "Org 2", "Org 3", "Org 4", "Org 5", "MLG")
ORG = ("org2", "org3", "org4", "org5")
TOTAL = "Total"
VERSION = "v3"


class SourceError(RuntimeError):
    """A file is missing or does not look like a HC & Attrition export."""


@dataclass(frozen=True)
class AttritionFile:
    path: Path
    month: str  # YYYY-MM
    as_of: date
    rows: int


@dataclass(frozen=True)
class Cube:
    """What a file gives: the stored totals (``nodes``, with ``depth`` 0 = country, 1 = Org 2 ... 4 = Org 5) and the ``leaves``."""

    nodes: pd.DataFrame
    leaves: pd.DataFrame
    rows: int


def month_label(month: str) -> str:
    y, m = month.split("-")
    return f"{('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[int(m) - 1]} {y}"


def date_of_name(name: str) -> date:
    """«HC & Attrition 31st Oct FY27.xlsx» -> 2026-10-31 (fiscal year FY27 runs Sep 2026 - Aug 2027)."""
    m = DATE_RE.search(name)
    if not m or m.group(2).lower() not in MONTHS:
        raise SourceError(f"Cannot read the date in the name of {name}: expected «<day> <month> FY<yy>»")
    month = MONTHS[m.group(2).lower()]
    fy = 2000 + int(m.group(3))
    return date(fy - 1 if month >= 9 else fy, month, int(m.group(1)))


def date_of_filters(text: str) -> date | None:
    """The last day of the period in the filter text of the tool: the day before the «before» date (or the only date given)."""
    found = [date(int(y), int(m), int(d)) for d, m, y in FILTER_DATE_RE.findall(text)]
    if not found:
        return None
    return found[-1] - timedelta(days=1) if len(found) >= 2 else found[0]


def candidates(sources_dir: Path = SOURCES_DIR) -> list[Path]:
    if not sources_dir.exists():
        return []
    return sorted(
        p for p in sources_dir.glob("*.xlsx") if NAME_RE.search(p.name) and not p.name.startswith("~$")
    )


def metric_name(header: str) -> str:
    """«Voluntary Attrition 12M» -> «voluntary_attrition_12m»."""
    return re.sub(r"[^a-z0-9]+", "_", header.lower().replace("%", "pct")).strip("_")


def _num(v: object) -> float:
    try:
        x = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if x != x else x


def _text(v: object) -> str:
    return "" if v is None else str(v).strip()


def _rows(path: Path) -> list[list[object]]:
    try:
        from python_calamine import CalamineWorkbook

        wb = CalamineWorkbook.from_path(str(path))
        return wb.get_sheet_by_name(wb.sheet_names[0]).to_python()
    except Exception as e:  # noqa: BLE001 - a corrupt or locked file is reported, not hidden
        raise SourceError(f"Cannot read {path.name}: {e}") from e


def parse(rows: list[list[object]], name: str = "") -> tuple[Cube, str]:
    """The cube of a flat export and the filter text printed under it (the period is in there)."""
    if not rows or [_text(c) for c in rows[0][:6]] != list(KEYS):
        raise SourceError(
            f"{name} is not the flat HC & Attrition export: the first row must be Country, Org 2, Org 3, Org 4, Org 5, MLG and the measures. "
            "(The old layout of stacked blocks is no longer read.)"
        )
    head = [_text(c) for c in rows[0]]
    measures = [(j, metric_name(c)) for j, c in enumerate(head) if j >= 6 and c]
    body: list[list[object]] = []
    footer = ""
    for r in rows[1:]:
        if not any(_text(c) for c in r):
            continue
        if (
            any(_text(c) for c in r[1:6])
            or _text(r[0]) in ("Total", "Andorra", "Spain", "Portugal")
            or (_text(r[0]) and any(_text(c) for c in r[6:]))
        ):
            body.append(r)
        else:
            footer += " " + _text(r[0])
    if "exceeded the allowed volume" in footer:
        countries = sorted({_text(r[0]) for r in body if _text(r[0]) not in ("", TOTAL)})
        raise SourceError(
            f"the export is incomplete: the tool stopped at its row limit ({len(rows) - 1:,} rows; «Exported data exceeded the allowed volume») "
            f"and only reaches {', '.join(countries) or 'part of the countries'}. Export only the rows that have data (hide the empty combinations of "
            "Org Unit 2-5 and level) or one country at a time."
        )
    if not body:
        raise SourceError(f"{name} has no data rows")
    nodes: list[dict[str, object]] = []
    leaves: list[dict[str, object]] = []
    for r in body:
        k = [_text(r[j]) if j < len(r) else "" for j in range(6)]
        rec: dict[str, object] = {m: _num(r[j]) if j < len(r) else 0.0 for j, m in measures}
        country, org, level = k[0], k[1:5], k[5]
        if country == TOTAL:
            continue  # the grand total of the file: the sum of the country totals (checked in Methodology)
        if TOTAL not in k:
            if level and country:
                leaves.append(
                    {
                        "country": country,
                        **dict(zip(ORG, [o or None for o in org], strict=True)),
                        "level": level,
                        **rec,
                    }
                )
            continue
        # a stored total: «Total» right after the last name and nothing after it (MLG = Total only for an Org 5)
        names = [o for o in org if o and o != TOTAL]
        depth = len(names)
        first_total = next((i for i, o in enumerate(org) if o == TOTAL), None)
        if first_total is not None:
            ok = first_total == depth and not level and all(not o for o in org[first_total + 1 :])
        else:
            ok = depth == 4 and level == TOTAL  # Org 5 total over all levels
        if ok:
            nodes.append(
                {
                    "country": country,
                    **dict(zip(ORG, [*names, *[None] * (4 - depth)], strict=True)),
                    "depth": depth,
                    **rec,
                }
            )
    if not nodes:
        raise SourceError(f"{name} has no total rows (cells «Total» in Org 2-5)")
    return Cube(pd.DataFrame(nodes), pd.DataFrame(leaves), len(body)), footer


def _read(path: Path) -> tuple[Cube, date]:
    rows = _rows(path)
    cube, footer = parse(rows, path.name)
    as_of = date_of_filters(footer)
    if as_of is None:
        as_of = date_of_name(path.name)  # no filter text: the name must say it
    return cube, as_of


def _cached(path: Path) -> tuple[Cube, date]:
    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}|{VERSION}".encode()).hexdigest()[:16]
    cache = CACHE_DIR / f"attrition-{key}.pkl"
    if cache.exists():
        try:
            return pd.read_pickle(cache)
        except Exception:  # noqa: BLE001 - a bad cache is rebuilt
            pass
    got = _read(path)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        pd.to_pickle(got, cache)
    except OSError:
        pass  # no cache is not an error
    return got


def load(sources_dir: Path = SOURCES_DIR) -> tuple[Cube, AttritionFile, list[tuple[str, str]]]:
    """The cube of the file in use (the most recently saved one that can be read), that file, and the files NOT used with the reason.

    A file that cannot be read is reported, never silently dropped, and does not hide a good one; if none can be read the first
    reason is raised.
    """
    problems: list[tuple[str, str]] = []
    for p in sorted(candidates(sources_dir), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            cube, as_of = _cached(p)
        except SourceError as e:
            problems.append((p.name, str(e)))
            continue
        return cube, AttritionFile(p, f"{as_of.year}-{as_of.month:02d}", as_of, cube.rows), problems
    if problems:
        raise SourceError(f"{problems[0][0]}: {problems[0][1]}")
    raise SourceError(f"No «HC & Attrition.xlsx» file in {sources_dir}")
