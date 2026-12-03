"""Holds the loaded Recruiting files; looks at the folder again (cheaply) so a new month's file is picked up while the API runs."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from app.talent import source
from app.talent.engine import Talent

_RECHECK_SECONDS = 5.0


class TalentStore:
    def __init__(self, sources_dir: Path | None = None, engine: Talent | None = None):
        self._dir = sources_dir
        self._engine = engine  # injected (tests) or loaded lazily
        self._key: tuple | None = None
        self._checked = 0.0
        self._lock = threading.Lock()

    def _signature(self) -> tuple:
        return tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in source.candidates(self._dir or source.SOURCES_DIR))

    def get(self) -> Talent:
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
                    raise source.SourceError(f"No «Datos Dashboard <month>.xlsx» file in {self._dir or source.SOURCES_DIR}")
                frames, dates, files = source.load(self._dir or source.SOURCES_DIR)
                self._engine = Talent(frames, dates, files)
                self._key = key
            return self._engine
