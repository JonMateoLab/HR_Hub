"""The «ATP Variations» table of the TP&O dashboard (Full Year FY27): commitment against current plan and the gap (the dashboard's proposal columns are not read).

These figures are NOT in the ATP export (``source.py``): the team's dashboard HTML (``Dashboard_SPP_Iberia_FY27_*.html``, next to
the repo folder) carries them as arrays in its script. This module reads those arrays from the file, nothing is typed in here:
the most recently saved ``Dashboard_SPP_Iberia_FY*.html`` is used, the rows are validated, the gap (current − commitment) is
calculated, and the totals are checked against the sum of their rows. The table is cut by group only (no filters). Override the
folder with HCPLAN_SOURCES_DIR.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.hcplan.source import SOURCES_DIR, SourceError

_FILE = "Dashboard_SPP_Iberia_FY*.html"
KEYS = ("hires", "voluntary", "involuntary", "pct_org")


@dataclass(frozen=True)
class FullYear:
    file: str
    stamp: str | None
    rows: list[dict[str, Any]]
    total: dict[str, Any]
    checks: list[dict[str, Any]]


def find_dashboard(sources_dir: Path = SOURCES_DIR) -> Path:
    found = [p for p in sources_dir.glob(_FILE) if not p.name.startswith("~$")]
    if not found:
        raise SourceError(f"No «{_FILE}» file in {sources_dir}")
    return max(found, key=lambda p: p.stat().st_mtime_ns)


def _array(text: str, name: str) -> Any:
    """The JavaScript array assigned to ``const <name>=`` in the dashboard's script, read as data (N = null, single quotes)."""
    m = re.search(rf"const\s+{name}\s*=\s*", text)
    if not m:
        raise SourceError(f"The dashboard has no «{name}» table")
    i = m.end()
    if text[i] != "[":
        raise SourceError(f"«{name}» is not a table in the dashboard")
    depth, j, quote = 0, i, ""
    while j < len(text):
        ch = text[j]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        j += 1
    raw = text[i : j + 1]
    raw = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
    raw = re.sub(r"(?<![\w\"'])N(?![\w\"'])", "null", raw)
    raw = raw.replace("'", '"')
    try:
        return json.loads(raw)
    except ValueError as e:
        raise SourceError(f"Cannot read the «{name}» table of the dashboard: {e}") from e


def _block(v: Any, what: str) -> dict[str, Any] | None:
    if v is None:
        return None
    if not isinstance(v, list) or len(v) != 4:
        raise SourceError(f"{what}: expected 4 values, got {v!r}")
    return dict(zip(KEYS, v, strict=True))


def _row(r: list[Any]) -> dict[str, Any]:
    if len(r) < 5 or not isinstance(r[0], str):
        raise SourceError(f"Unexpected row in the dashboard table: {r!r}")
    name = r[0]
    commitment, current = _block(r[1], f"{name} commitment"), _block(r[2], f"{name} current")
    gap = None
    if commitment and current:
        gap = {k: current[k] - commitment[k] for k in ("hires", "voluntary", "involuntary")} | {"pct_org": r[4]}
    return {"group": name, "commitment": commitment, "current": current, "gap": gap}


def _checks(rows: list[dict[str, Any]], total: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for block in ("commitment", "current"):
        if not total.get(block):
            continue
        for k in ("hires", "voluntary", "involuntary"):
            s = sum(r[block][k] for r in rows if r[block])
            out.append({"id": f"{block}-{k}", "block": block, "measure": k, "sum": s, "total": total[block][k], "ok": s == total[block][k]})
    return out


def parse(text: str, name: str) -> FullYear:
    fy, fyt = _array(text, "FY"), _array(text, "FYT")
    if not isinstance(fy, list) or not isinstance(fyt, list):
        raise SourceError("The Full Year table of the dashboard is not a table")
    # a line with only a proposal (ACN Construct) has nothing to show without the proposal columns
    rows = [x for x in (_row(r) for r in fy) if x["commitment"] or x["current"]]
    total = _row(fyt[:5])
    st = re.search(r"ATP export:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", text)
    return FullYear(name, st.group(1) if st else None, rows, total, _checks(rows, total))


_cache: dict[tuple[str, int, int], FullYear] = {}


def load(sources_dir: Path = SOURCES_DIR) -> FullYear:
    p = find_dashboard(sources_dir)
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key not in _cache:
        _cache.clear()
        _cache[key] = parse(p.read_text(encoding="utf-8", errors="replace"), p.name)
    return _cache[key]


def view(fy: FullYear) -> dict[str, Any]:
    return {
        "file": fy.file,
        "stamp": fy.stamp,
        "rows": fy.rows,
        "total": fy.total,
        "checks": fy.checks,
    }
