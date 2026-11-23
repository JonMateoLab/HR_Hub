"""Filesystem locations (repo root, data, reports, confidential sources).

TRACE: TDS-§1, TDS-§4 (state lives in data/, gitignored)
"""

from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
CONFIG_DIR = BACKEND_DIR / "config"
VIEWS_DIR = CONFIG_DIR / "views"
DATA_DIR = Path(os.environ.get("SPP_DATA_DIR", REPO_ROOT / "data"))
LOADS_DIR = DATA_DIR / "loads"
REPORTS_DIR = Path(os.environ.get("SPP_REPORTS_DIR", REPO_ROOT / "reports"))

# Confidential inputs live OUTSIDE the repo and are read-only.
SOURCES_DIR = Path(os.environ.get("SPP_SOURCES_DIR", REPO_ROOT.parent / "sources"))
BOOK1_PATH = SOURCES_DIR / "data" / "FY27-09-Sep" / "Book1.xlsx"
PRD_REF_PATH = (
    SOURCES_DIR / "reference" / "prd-close" / "FY27-09-Sep" / "PRD Iberia Sep FY27 Close Unlocked.xlsx"
)
