"""Reads the ATP export (``All Iberia MU - ATP Data Export_FY27_as of 11-20.xlsb``) that sits next to the repo folder.

The «Data» sheet is a long table: one row per organisation × country × level × month × metric (hundreds of thousands of rows).
It is read once with ``python-calamine`` (fast, handles .xlsb), reduced to the columns the HC Plan needs, summed over the
rest, and kept in memory until the file changes. The file is confidential: nothing is written anywhere.

Override the folder with HCPLAN_SOURCES_DIR, or the file with HCPLAN_ATP_PATH.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from app.paths import REPO_ROOT

SOURCES_DIR = Path(os.environ.get("HCPLAN_SOURCES_DIR", REPO_ROOT.parent))

_NAME_RE = re.compile(r"ATP Data Export_FY(\d{2})_as of (\d{2})-(\d{2})", re.IGNORECASE)

# the columns of the «Data» sheet the engine uses (the rest are plan names, org levels 4+, codes…)
_KEEP = {
    "Data Type": "dtype",
    "Year": "year",
    "Quarter": "quarter",
    "Month": "month",
    "Metrics": "metric",
    "Value": "value",
    "Country": "country",
    "Org. Unit Level 01": "l1",
    "Org. Unit Level 02": "l2",
    "Org. Unit Level 03": "l3",
    "Org. Unit Level 05": "l5",
    "Org. Unit Level 06": "l6",
    "Management Level Group": "mlg",
}


class SourceError(RuntimeError):
    """The ATP export is missing or does not look like one."""


@dataclass(frozen=True)
class AtpMeta:
    file: str
    fy: int  # the plan year, e.g. 2027
    as_of: date  # the date in the file name
    prior_fy: int


def find_atp(sources_dir: Path = SOURCES_DIR) -> Path:
    """The ATP export to use: ``HCPLAN_ATP_PATH`` if set, else the most recent ``ATP Data Export_FYnn_as of MM-DD`` by the
    date in its name (not by modification time, which copying files shuffles)."""
    env = os.environ.get("HCPLAN_ATP_PATH")
    if env:
        return Path(env)
    found = [p for p in sources_dir.glob("*ATP Data Export*.xlsb") if not p.name.startswith("~$") and _NAME_RE.search(p.name)]
    if not found:
        raise SourceError(f"No «ATP Data Export_FYnn_as of MM-DD.xlsb» file in {sources_dir}")

    def key(p: Path) -> tuple[int, int, int]:
        fy, mm, dd = (int(x) for x in _NAME_RE.search(p.name).groups())  # type: ignore[union-attr]
        return fy, (mm - 9) % 12, dd  # fiscal order: September first

    return max(found, key=key)


def meta_of(path: Path) -> AtpMeta:
    m = _NAME_RE.search(path.name)
    if not m:
        raise SourceError(f"The file name does not carry its plan year and date: {path.name}")
    fy2, mm, dd = (int(x) for x in m.groups())
    fy = 2000 + fy2
    year = fy - 1 if mm >= 9 else fy  # the fiscal year starts on 1 September
    return AtpMeta(path.name, fy, date(year, mm, dd), fy - 1)


def read_frame(path: Path) -> pd.DataFrame:
    """The Data sheet reduced to what the engine needs, with numbers as numbers and the fiscal year as an int."""
    from python_calamine import CalamineWorkbook

    try:
        wb = CalamineWorkbook.from_path(str(path))
        rows = wb.get_sheet_by_name("Data").to_python()
    except Exception as e:  # noqa: BLE001  any reader error means the file is unusable
        raise SourceError(f"Cannot read the «Data» sheet of {path.name}: {e}") from e
    if not rows:
        raise SourceError(f"The «Data» sheet of {path.name} is empty")
    header = [str(h) for h in rows[0]]
    missing = [c for c in _KEEP if c not in header]
    if missing:
        raise SourceError(f"The «Data» sheet of {path.name} lacks the columns {missing}")
    idx = {c: header.index(c) for c in _KEEP}
    df = pd.DataFrame({name: [r[i] if i < len(r) else "" for r in rows[1:]] for c, i in idx.items() for name in [_KEEP[c]]})
    df["value"] = pd.to_numeric(df["value"], errors="coerce").fillna(0.0)
    df["year"] = pd.to_numeric(df["year"].astype(str).str.extract(r"(\d{4})")[0], errors="coerce")
    df = df.dropna(subset=["year"])
    df["fy"] = df["year"].astype(int)
    df["q"] = pd.to_numeric(df["quarter"].astype(str).str.extract(r"(\d)")[0], errors="coerce").fillna(0).astype(int)
    df["mon"] = pd.to_datetime(df["month"].astype(str), format="%B-%Y", errors="coerce")  # «All Months» rows stay NaT
    keys = ["dtype", "fy", "q", "mon", "metric", "country", "l1", "l2", "l3", "l5", "l6", "mlg"]
    for k in ("dtype", "metric", "country", "l1", "l2", "l3", "l5", "l6", "mlg"):
        df[k] = df[k].astype(str)
    # NaT never groups: keep the «All Months» rows by grouping on a text key, then restore it
    df["_mon"] = df["mon"].dt.strftime("%Y-%m").fillna("ALL")
    out = df.groupby([k if k != "mon" else "_mon" for k in keys], as_index=False)["value"].sum()
    out["mon"] = pd.to_datetime(out["_mon"], format="%Y-%m", errors="coerce")
    return out.drop(columns="_mon")
