"""Holds the loaded HC & Attrition export; looks at the folder again (cheaply) so a new file is picked up while the API runs."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from app.attrition import source
from app.attrition.engine import Attrition

_RECHECK_SECONDS = 5.0


class AttritionStore:
    def __init__(self, sources_dir: Path | None = None, engine: Attrition | None = None):
        self._dir = sources_dir
        self._engine = engine  # injected (tests) or loaded lazily
        self._key: tuple | None = None
        self._checked = 0.0
        self._lock = threading.Lock()

    def _signature(self) -> tuple:
        return tuple(
            (p.name, p.stat().st_mtime_ns, p.stat().st_size)
            for p in source.candidates(self._dir or source.SOURCES_DIR)
        )

    def get(self) -> Attrition:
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
                    raise source.SourceError(
                        f"No «HC & Attrition.xlsx» file in {self._dir or source.SOURCES_DIR}"
                    )
                cube, file, problems = source.load(self._dir or source.SOURCES_DIR)
                self._engine = Attrition(cube, file.as_of, [file], problems)
                self._key = key
            return self._engine
