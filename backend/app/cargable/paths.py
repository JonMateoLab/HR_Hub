"""Locations for the chargeability project. Confidential inputs live OUTSIDE the repo and are read-only.

By default the source files sit next to the repo folder (``Proyecto Forja/``); override with CARGABLE_SOURCES_DIR.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from app.paths import REPO_ROOT

CONFIG_DIR = REPO_ROOT / "backend" / "config" / "cargable"

# Persisted loads (derived from confidential data): gitignored, never leave the machine.
DATA_DIR = Path(os.environ.get("CARGABLE_DATA_DIR", REPO_ROOT / "data" / "cargable"))
LOADS_DIR = DATA_DIR / "loads"

SOURCES_DIR = Path(os.environ.get("CARGABLE_SOURCES_DIR", REPO_ROOT.parent))


_CUT_RE = re.compile(r"(\d{6})\.xlsx$", re.IGNORECASE)


def find_detalles(sources_dir: Path = SOURCES_DIR) -> list[Path]:
    """Every cut in the sources folder, oldest first. Each cut arrives with its date (YYMMDD) in the name, e.g.
    ``Detalle_Cargable_261115.xlsx``; the date in the NAME orders them (modification time is not reliable: copying or
    re-saving files shuffles it). ``~$`` lock files and files without a date are ignored."""
    found = [p for p in sources_dir.glob("Detalle_Cargable*.xlsx") if not p.name.startswith("~$") and _CUT_RE.search(p.name)]
    return sorted(found, key=lambda p: _CUT_RE.search(p.name).group(1))


def find_detalle(sources_dir: Path = SOURCES_DIR) -> Path:
    """The cut to use by default: ``CARGABLE_DETALLE_PATH`` if set, else the most recent one by the date in its name."""
    env = os.environ.get("CARGABLE_DETALLE_PATH")
    if env:
        return Path(env)
    found = find_detalles(sources_dir)
    return found[-1] if found else sources_dir / "Detalle_Cargable.xlsx"


DETALLE_PATH = find_detalle()
REFERENCE_HTML_PATH = SOURCES_DIR / "email_productivity_iberia_261115.html"
