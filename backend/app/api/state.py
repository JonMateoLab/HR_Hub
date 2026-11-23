"""Application state: the current load (via FinancialsRepository), view cache, auto-load at startup.

The API never touches Excel except through app.ingest (non-negotiable 7); views are always built by
app.engine.views.build_view and cached per (load, view, filters).

TRACE: REQ FR-01 (TDS §1, §8); non-negotiable 7
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from app.api import filters as F
from app.consulta.store import ConversationStore, SqliteConversationStore
from app.engine.views import FilterDef, ViewDef, ViewNode, build_view, load_view_defs
from app.ingest.loader import IngestError
from app.ingest.pipeline import ingest_book1, sha256_file
from app.panel.store import PanelStore
from app.paths import BOOK1_PATH, DATA_DIR, REPORTS_DIR
from app.repo.base import FinancialsRepository
from app.repo.factory import default_repository
from app.repo.parquet import RepositoryError

META_FILE = "api_meta.json"


class NoLoadError(LookupError):
    pass


@dataclass
class LoadedData:
    """Current load: manifest/DQ/meta in memory; the fact frame is LAZY (only legacy row-level callers —
    drill, filter options, Missing Rev — need it; views and exports go through repo.aggregate)."""

    load_id: str
    manifest: dict[str, Any]
    dq: dict[str, Any]
    meta: dict[str, Any]
    repo: FinancialsRepository | None = field(default=None, repr=False)
    _fact: pd.DataFrame | None = field(default=None, repr=False)
    _distinct: dict[str, pd.Series] = field(default_factory=dict, repr=False)

    def distinct_frame(self, columns: list[str]) -> pd.DataFrame:
        """Frame holding only the distinct non-blank labels of ``columns`` (filter options, period lookup),
        via repo.aggregate: no need to materialise the 13k x 107 fact."""
        if self._fact is not None:
            return self._fact
        cols: dict[str, pd.Series] = {}
        for c in columns:
            if c not in self._distinct:
                rows = (
                    self.repo.aggregate(
                        {"measures": ["Sales"], "group_by": [c], "load_id": self.load_id}  # type: ignore[arg-type]
                    )
                    if self.repo
                    else []
                )
                self._distinct[c] = pd.Series([r[c] for r in rows if r[c] is not None], dtype="str")
            cols[c] = self._distinct[c]
        return pd.DataFrame(cols)

    @property
    def fact(self) -> pd.DataFrame:
        if self._fact is None:
            if self.repo is None:
                raise NoLoadError("fact not available")
            self._fact = self.repo.get_fact(self.load_id)
        return self._fact

    @property
    def period_label(self) -> str:
        p = self.manifest.get("period") or {}
        month, quarter = p.get("month"), p.get("quarter")
        fy = self.meta.get("fy")
        if month and fy:
            return f"{month} {fy}"
        return f"{month} · {quarter}" if month else "sin periodo"

    @property
    def period_key(self) -> str:
        p = self.manifest.get("period") or {}
        return (
            "-".join(x for x in (self.meta.get("fy"), p.get("month"), p.get("quarter")) if x) or self.load_id
        )


@dataclass
class AppState:
    repo: FinancialsRepository = field(default_factory=default_repository)
    auto_book1: Path | None = BOOK1_PATH
    reports_dir: Path = REPORTS_DIR
    tracking_db: Path = DATA_DIR / "missing_rev_tracking.sqlite"
    # SPP_CONVERSATIONS_DB isolates test/e2e runs from the real user's history (make api-test).
    conversations_db: Path = field(
        default_factory=lambda: Path(os.environ.get("SPP_CONVERSATIONS_DB") or DATA_DIR / "consulta.sqlite")
    )
    _conversations: ConversationStore | None = None
    _panel: PanelStore | None = None
    defs: dict[str, ViewDef] = field(default_factory=load_view_defs)
    _loaded: LoadedData | None = None
    _views: dict[tuple[str, str, str], ViewNode] = field(default_factory=dict)
    _lens: dict[tuple[str, str, str], Any] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)

    # ------------------------------------------------------------ consulta history (FR-14)
    @property
    def conversations(self) -> ConversationStore:
        """Lazy so the sqlite file is only created when Consulta history is used; tests can inject a store."""
        with self.lock:
            if self._conversations is None:
                self._conversations = SqliteConversationStore(self.conversations_db)
            return self._conversations

    @property
    def panel(self) -> PanelStore:
        """Mi panel cards (ADR-0042): a sibling table in the conversations database, so tests and `make api-test` isolate it."""
        with self.lock:
            if self._panel is None:
                self._panel = PanelStore(self.conversations_db)
            return self._panel

    # ------------------------------------------------------------ loads
    @staticmethod
    def _fy_from_path(path: Path) -> str | None:
        m = re.search(r"(FY\d{2})", str(path))
        return m.group(1) if m else None

    def current(self) -> LoadedData:
        with self.lock:
            lid = self.repo.current_load_id()
            if not lid:
                raise NoLoadError("Todavía no hay ninguna carga")
            if self._loaded is None or self._loaded.load_id != lid:
                try:
                    self._loaded = LoadedData(
                        lid,
                        self.repo.get_manifest(lid),
                        self.repo.get_dq(lid),
                        self.repo.get_meta(lid),
                        self.repo,
                    )
                except RepositoryError as e:
                    raise NoLoadError(str(e)) from e
                self._views.clear()
                self._lens.clear()
            return self._loaded

    def has_load(self) -> bool:
        return bool(self.repo.current_load_id())

    def ingest(self, path: Path) -> LoadedData:
        """Book1 -> repo (IngestError propagates: the previous load stays current, TDS §12)."""
        load = ingest_book1(path)
        with self.lock:
            self.repo.save_load(load)
            meta = {"source_path": str(path), "fy": self._fy_from_path(path)}
            self.repo.set_meta(load.load_id, meta)
            self._loaded = None
        return self.current()

    def ensure_loaded(self) -> LoadedData | None:
        """Startup: keep the current load; if there is none, auto-load the real Sep FY27 Book1."""
        if self.has_load():
            d = self.current()
            if not d.meta and self.auto_book1 and self.auto_book1.exists():
                if sha256_file(self.auto_book1) == d.manifest.get("sha256"):
                    meta = {"source_path": str(self.auto_book1), "fy": self._fy_from_path(self.auto_book1)}
                    self.repo.set_meta(d.load_id, meta)
                    d.meta = meta
            return d
        if self.auto_book1 and self.auto_book1.exists():
            try:
                return self.ingest(self.auto_book1)
            except IngestError:
                return None
        return None

    # ------------------------------------------------------------ views
    def global_filters(self, filters: dict[str, str]) -> dict[str, FilterDef]:
        d = self.current()
        return F.to_engine(filters, d.distinct_frame(["Quarter"]) if "period" in filters else pd.DataFrame())

    def view(self, view_id: str, filters: dict[str, str]) -> ViewNode:
        d = self.current()
        key = (d.load_id, view_id, F.canonical(filters))
        with self.lock:
            node = self._views.get(key)
            if node is None:
                if view_id not in self.defs:
                    raise KeyError(view_id)
                node = build_view(
                    self.repo,
                    self.defs[view_id],
                    defs=self.defs,
                    global_filters=self.global_filters(filters),
                    load_id=d.load_id,
                )
                self._views[key] = node
            return node

    def cached_lens(self, key: tuple[str, str, str], build):
        with self.lock:
            if key not in self._lens:
                self._lens[key] = build()
            return self._lens[key]

    # ------------------------------------------------------------ reports
    def report_identity(self) -> str:
        """Identity of `reports/reconciliation.json` (mtime + size; "none" when absent). Part of every cache key whose
        value reads the report (lens alerts, Consulta answers): a reconcile run must not be served from before it."""
        try:
            st = (self.reports_dir / "reconciliation.json").stat()
        except FileNotFoundError:
            return "none"
        return f"{st.st_mtime_ns}:{st.st_size}"

    def reconciliation_report(self) -> dict[str, Any] | None:
        """reports/reconciliation.json when it belongs to the current load; else None (not shown as 100 %)."""
        p = self.reports_dir / "reconciliation.json"
        if not p.exists():
            return None
        rep = json.loads(p.read_text(encoding="utf-8"))
        if rep.get("load", {}).get("load_id") != self.current().load_id:
            return None
        return rep
