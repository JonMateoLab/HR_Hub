"""Reads the monthly Recruiting file (``Datos Dashboard <month>.xlsx``) kept in the usual folder next to the repo folder.

One sheet, one row per requisition (``FICHERO = Demanda``) or per candidate (``FICHERO = Candidatos``). The file holds personal
data (recruiter and candidate names, the leaders in the organisation names): it is reduced here to the columns the portal
aggregates, and names never leave this module. The leaders' names that Workday appends to each Org Unit («Digital Core (Name)»)
are cut off.

The **report date** of a file is the last day of the month of the latest candidate status change in it (an October file whose
last change is the 27th is the 31 Oct 2026 report). The month key is that month, so naming is free, and if two files fall in
the same month the later report wins. The reduced table is cached in ``data/talent-cache`` until the file changes.

Override the folder with TALENT_SOURCES_DIR.
"""

from __future__ import annotations

import calendar
import hashlib
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from app.paths import DATA_DIR, REPO_ROOT

SOURCES_DIR = Path(os.environ.get("TALENT_SOURCES_DIR", REPO_ROOT.parent))
CACHE_DIR = DATA_DIR / "talent-cache"
NAME_RE = re.compile(r"datos dashboard", re.IGNORECASE)

COLS = {
    "FICHERO": "file",
    "Status": "status",
    "Management Level": "level",
    "Posiciones": "pos",
    "Country": "country",
    "SUP.ORG1": "l1",
    "SUP.ORG2": "l2",
    "SUP.ORG3": "l3",
    "Skill": "skill",
    "City": "city",
    "Start Date": "sd",
    "RQ Status Date": "rd",
    "Source": "source",
    "Reason": "reason",
    "External or Internal": "ext",
    "Last Status Change Date": "changed",
}


# Columns the Partners sheet reads when the file has them (older files do not): the Org Unit L4 and the Workday Job Type are kept;
# the Job Profile, the Justification and the Candidate Pool (which carries recruiters' names) are used only to tell if a row is a
# 10K/15K one, and are dropped.
OPTIONAL = {"SUP.ORG4": "l4", "Job Type": "jtype"}
TEN_K_PROFILES = (
    "forward deployed engineering",
    "ai native sw engineering",
    "ai/ml computational science",
    "knowledge engineering",
    "ai llm technology architecture",
    "ai infrastructure architecture",
    "ai value engineering",
    "ai solution engineering",
    "enterprise ai value strategy",
)


def _is_10k(raw: pd.DataFrame) -> pd.Series:
    """10K/15K: a project Job Profile, a 10K/15K justification or, for candidates, a P10k/P15k candidate pool."""

    def col(name: str) -> pd.Series:
        return raw[name].astype("string").fillna("").str.lower() if name in raw.columns else pd.Series("", index=raw.index, dtype="string")

    prof = col("Job Profile").str.replace("software", "sw", regex=False).str.strip()
    by_profile = pd.Series(False, index=raw.index)
    for name in TEN_K_PROFILES:
        by_profile |= prof.str.startswith(name)
    just = col("Justification").str.contains(r"1[05]k", regex=True)
    pool = col("Candidate Pool").str.contains(r"p1[05]k", regex=True)
    return (by_profile | just | pool).fillna(False).astype(bool)


class SourceError(RuntimeError):
    """A file is missing or does not look like a Recruiting file."""


@dataclass(frozen=True)
class TalentFile:
    path: Path
    month: str  # YYYY-MM of the report date
    as_of: date
    rows: int


def month_label(month: str) -> str:
    y, m = month.split("-")
    return f"{('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[int(m) - 1]} {y}"


def candidates(sources_dir: Path = SOURCES_DIR) -> list[Path]:
    if not sources_dir.exists():
        return []
    return sorted(p for p in sources_dir.glob("*.xlsx") if NAME_RE.search(p.name) and not p.name.startswith("~$"))


def _read(path: Path) -> pd.DataFrame:
    try:
        raw = pd.read_excel(path, engine="calamine", dtype=str, sheet_name=0)
    except Exception as e:  # noqa: BLE001 - a corrupt or locked file is reported, not hidden
        raise SourceError(f"Cannot read {path.name}: {e}") from e
    raw.columns = [str(c).strip() for c in raw.columns]
    missing = [c for c in COLS if c not in raw.columns]
    if missing:
        raise SourceError(f"{path.name} does not look like a Recruiting file: missing {', '.join(missing[:4])}")
    df = raw[list(COLS)].rename(columns=COLS)
    for c in df.columns:
        df[c] = df[c].astype("string").str.strip().replace({"": pd.NA, "0": pd.NA, "0.0": pd.NA, "N/A": pd.NA})
    df["kind"] = df["file"].map({"Demanda": "D", "Candidatos": "C"})
    df = df[df["kind"].notna()].copy()
    for src, dst in OPTIONAL.items():
        df[dst] = raw.loc[df.index, src].astype("string").str.strip().replace({"": pd.NA, "0": pd.NA, "0.0": pd.NA, "N/A": pd.NA}) if src in raw.columns else pd.NA
    df["k"] = _is_10k(raw.loc[df.index])
    df["pos"] = pd.to_numeric(raw.loc[df.index, "Posiciones"], errors="coerce").fillna(0).astype(int)
    for c in ("l1", "l2", "l3", "l4"):
        df[c] = df[c].astype("string").str.replace(r"\s*\(.*\)\s*$", "", regex=True)  # «Unit (Leader (Inherited))»
    for c in ("sd", "rd", "changed"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    df = df.drop(columns=["file"])
    if not df["changed"].notna().any():
        raise SourceError(f"{path.name} has no candidate status dates, so its report date cannot be told")
    for c in ("status", "level", "country", "l1", "l2", "l3", "skill", "city", "source", "reason", "ext", "kind", "l4", "jtype"):
        df[c] = df[c].astype("category")
    return df.reset_index(drop=True)


def report_date(df: pd.DataFrame) -> date:
    last = df["changed"].max()
    return date(last.year, last.month, calendar.monthrange(last.year, last.month)[1])


def _cached(path: Path) -> pd.DataFrame:
    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}|v3".encode()).hexdigest()[:16]
    cache = CACHE_DIR / f"talent-{key}.pkl"
    if cache.exists():
        try:
            return pd.read_pickle(cache)
        except Exception:  # noqa: BLE001 - a bad cache is rebuilt
            pass
    df = _read(path)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        df.to_pickle(cache)
    except OSError:
        pass  # no cache is not an error
    return df


def load(sources_dir: Path = SOURCES_DIR) -> tuple[dict[str, pd.DataFrame], dict[str, date], list[TalentFile]]:
    """{month: frame}, {month: report date}, and the files used (one per month)."""
    frames: dict[str, pd.DataFrame] = {}
    dates: dict[str, date] = {}
    used: dict[str, TalentFile] = {}
    for p in candidates(sources_dir):
        df = _cached(p)
        as_of = report_date(df)
        month = f"{as_of.year}-{as_of.month:02d}"
        old = used.get(month)
        if old is None or p.stat().st_mtime > old.path.stat().st_mtime:
            used[month] = TalentFile(p, month, as_of, len(df))
            frames[month] = df
            dates[month] = as_of
    return frames, dates, sorted(used.values(), key=lambda f: f.month)
