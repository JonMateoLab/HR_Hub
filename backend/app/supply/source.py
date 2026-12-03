"""Reads the monthly Supply (Availability) and Demand files from the usual folder next to the repo folder.

Files kept side by side in the usual folder (the one next to the repo folder), one per month. Only Availability is read for now;
the Demand reader is ready but its sheet is not built:

* **Availability** (``AV para PPT …`` / ``Availability …``): one row per person, with the staffable status and the AE status
  («Long Term Available» = LTA).
* **Demand** (``Demanda …`` / ``Demand …``): one row per role, with its status, sold flag, overdue flag and fulfilment unit.

The month of a file is the one in its **Snapshot Date column**, not the one in its name, so naming is free. If a month has
two files of a kind, the one with the later snapshot date wins. Reading an .xlsx of 15 000 rows takes some seconds, so the
reduced table is cached in ``data/supply-demand-cache`` and reused until the file changes. The files are confidential:
nothing but that reduced cache is written, and it stays under ``data/`` (never in git).

Override the folder with SUPPLY_SOURCES_DIR.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from app.paths import DATA_DIR, REPO_ROOT

SOURCES_DIR = Path(os.environ.get("SUPPLY_SOURCES_DIR", REPO_ROOT.parent))  # the usual folder, next to the repo folder
CACHE_DIR = DATA_DIR / "supply-demand-cache"

SUPPLY_NAME = re.compile(r"availab|^av para ppt|^av ", re.IGNORECASE)
DEMAND_NAME = re.compile(r"demand", re.IGNORECASE)  # «Demand», «Demanda»

# the columns each file contributes
SUPPLY_COLS = {
    "Snapshot Date": "snap",
    "Resource Management Level Group": "level",
    "Resource Org Unit Level 2": "l2",
    "Resource Org Unit Level 3": "l3",
    "Resource Org Unit Level 4": "l4",
    "Resource Country/Territory": "country",
    "Resource Staffable Detailed Status": "status",
    "AE Status": "ae",
}
DEMAND_COLS = {
    "Snapshot Date": "snap",
    "Project Supervising Entity L2": "pl2",
    "Role Status": "status",
    "Role is Sold": "sold",
    "Role is Overdue": "overdue",
    "Role Overdue-Days": "overdue_days",
    "Role Fulfillment L3": "l3",
    "Role Country/Territory": "country",
    "Role Management Level Group From": "level",
    "Project Client": "client",
    "Role Priority": "priority",
}


class SourceError(RuntimeError):
    """A file is missing or does not look like a Supply or Demand file."""


@dataclass(frozen=True)
class SourceFile:
    kind: str  # "supply" | "demand"
    path: Path
    month: str  # YYYY-MM of the snapshot date
    as_of: date
    rows: int


def month_label(month: str) -> str:
    y, m = month.split("-")
    return f"{('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[int(m) - 1]} {y}"


def candidates(sources_dir: Path = SOURCES_DIR) -> dict[str, list[Path]]:
    """The files of each kind in the folder (not its sub-folders: the usual folder also holds the repo)."""
    out: dict[str, list[Path]] = {"supply": [], "demand": []}
    if not sources_dir.exists():
        return out
    for p in sorted(sources_dir.glob("*.xlsx")):
        if p.name.startswith("~$"):
            continue
        if DEMAND_NAME.search(p.name):
            out["demand"].append(p)
        elif SUPPLY_NAME.search(p.name):
            out["supply"].append(p)
    return out


def _clean(v: pd.Series) -> pd.Series:
    return v.astype("string").str.strip().replace({"": pd.NA})


def _snapshot(raw: pd.Series) -> pd.Series:
    """«2026-10-31 00:00:00» (Availability) or «10/31/26» (Demand) -> date."""
    s = raw.astype("string").str.strip()
    a = pd.to_datetime(s, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    b = pd.to_datetime(s, format="%m/%d/%y", errors="coerce")
    c = pd.to_datetime(s, format="%Y-%m-%d", errors="coerce")
    return a.fillna(b).fillna(c)


def _read(path: Path, kind: str) -> pd.DataFrame:
    cols = SUPPLY_COLS if kind == "supply" else DEMAND_COLS
    try:
        raw = pd.read_excel(path, engine="calamine", dtype=str, sheet_name=0)
    except Exception as e:  # noqa: BLE001 - a corrupt or locked file is reported, not hidden
        raise SourceError(f"Cannot read {path.name}: {e}") from e
    missing = [c for c in cols if c not in raw.columns]
    if missing:
        raise SourceError(f"{path.name} does not look like a {kind} file: missing {', '.join(missing[:4])}")
    df = raw[list(cols)].rename(columns=cols)
    df["snap"] = _snapshot(df["snap"])
    df = df[df["snap"].notna()].copy()  # the footer rows of the export («Selection Status: …») have no date
    for c in df.columns:
        if c != "snap":
            df[c] = _clean(df[c])
    if kind == "demand":
        df = df[df["pl2"] == "SPP"].copy()  # roles of projects supervised by SPP (as the dashboard's footnote says)
        df["sold"] = df["sold"].eq("Yes")
        df["overdue"] = df["overdue"].eq("Yes")
    else:
        df["lta"] = df["ae"].eq("Long Term Available")
    if df.empty:
        raise SourceError(f"{path.name} has no rows for SPP")
    for c in ("level", "l3", "country", "status", "client", "l2", "l4", "pl2", "priority"):
        if c in df.columns:
            df[c] = df[c].astype("category")
    return df.reset_index(drop=True)


def _cached(path: Path, kind: str) -> pd.DataFrame:
    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}|{kind}|v2".encode()).hexdigest()[:16]
    cache = CACHE_DIR / f"{kind}-{key}.pkl"
    if cache.exists():
        try:
            return pd.read_pickle(cache)
        except Exception:  # noqa: BLE001 - a bad cache is rebuilt
            pass
    df = _read(path, kind)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        df.to_pickle(cache)
        for old in CACHE_DIR.glob(f"{kind}-*.pkl"):
            if old != cache and old.stat().st_mtime < cache.stat().st_mtime - 1:
                pass  # kept: other months' caches are still valid
    except OSError:
        pass  # no cache is not an error
    return df


def load(sources_dir: Path = SOURCES_DIR, kinds: tuple[str, ...] = ("supply",)) -> tuple[dict[str, dict[str, pd.DataFrame]], list[SourceFile]]:
    """{kind: {month: frame}} plus the list of files used (one per kind and month)."""
    frames: dict[str, dict[str, pd.DataFrame]] = {"supply": {}, "demand": {}}
    used: dict[tuple[str, str], SourceFile] = {}
    for kind, paths in candidates(sources_dir).items():
        if kind not in kinds:  # Demand is not shown yet: its files are not even read
            continue
        for p in paths:
            df = _cached(p, kind)
            as_of = df["snap"].max().date()
            month = f"{as_of.year}-{as_of.month:02d}"
            old = used.get((kind, month))
            if old is None or as_of > old.as_of:
                used[(kind, month)] = SourceFile(kind, p, month, as_of, len(df))
                frames[kind][month] = df
    return frames, sorted(used.values(), key=lambda f: (f.kind, f.month))
