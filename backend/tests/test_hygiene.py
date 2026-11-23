"""No confidential artefact is tracked by git. TRACE: TDS §9 inv. 6; PRD §4.5; .claude/git.md."""

from __future__ import annotations

import subprocess

import pytest

from app.paths import REPO_ROOT

FORBIDDEN_SUFFIXES = (".xlsx", ".xlsm", ".xls", ".parquet", ".sqlite", ".sqlite3", ".db")
FORBIDDEN_PREFIXES = ("data/", "exports/", "sources/", "knowledge/books/")


def _tracked() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files"], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError) as e:  # pragma: no cover
        pytest.skip(f"SKIPPED (not passed): git not available: {e}")
    return out.splitlines()


def test_no_data_files_tracked():
    bad = [
        f
        for f in _tracked()
        if f.lower().endswith(FORBIDDEN_SUFFIXES)
        or f.startswith(FORBIDDEN_PREFIXES)
        or (f.startswith("reports/") and f.endswith(".json"))
    ]
    assert bad == [], f"confidential/binary files tracked by git: {bad}"


def test_gitignore_covers_data_patterns():
    text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pat in ("data/", "exports/", "reports/*.json", "*.xlsx", "*.parquet", "*.sqlite", "sources/"):
        assert pat in text, f".gitignore must list {pat}"
