"""Holds the loaded Supply and Demand files; looks at the folder again (cheaply) so a new month's file is picked up while the API runs."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from app.supply import source
from app.supply.engine import SupplyDemand

_RECHECK_SECONDS = 5.0


class SupplyStore:
    def __init__(self, sources_dir: Path | None = None, engine: SupplyDemand | None = None):
        self._dir = sources_dir
        self._engine = engine  # injected (tests) or loaded lazily
        self._key: tuple | None = None
        self._checked = 0.0
        self._lock = threading.Lock()

    def _signature(self) -> tuple:
        d = self._dir or source.SOURCES_DIR
        files = source.candidates(d)
        return tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for kind in ("supply",) for p in files[kind])

    def get(self) -> SupplyDemand:
        if self._engine is not None and self._dir is None:
            return self._engine
        with self._lock:
            now = time.monotonic()
            if self._engine is not None and now - self._checked < _RECHECK_SECONDS:
                return self._engine
            key = self._signature()
            self._checked = now
            if self._engine is None or key != self._key:
                if not key:
                    raise source.SourceError(f"No Availability files («AV para PPT …») in {self._dir or source.SOURCES_DIR}")
                frames, files = source.load(self._dir or source.SOURCES_DIR)
                self._engine = SupplyDemand(frames, files)
                self._key = key
            return self._engine
