"""Holds the loaded ATP export: read once (a few seconds), reloaded only when the file changes."""

from __future__ import annotations

import threading
from pathlib import Path

from app.hcplan import source
from app.hcplan.engine import Plan


class PlanStore:
    def __init__(self, path: Path | None = None, plan: Plan | None = None):
        self._path = path
        self._plan = plan  # injected (tests) or loaded lazily
        self._key: tuple[str, int, int] | None = None
        self._lock = threading.Lock()

    def get(self) -> Plan:
        if self._plan is not None and self._path is None:
            return self._plan
        with self._lock:
            path = self._path or source.find_atp()
            st = path.stat()  # FileNotFoundError is a SourceError for the caller
            key = (str(path), st.st_mtime_ns, st.st_size)
            if self._plan is None or key != self._key:
                self._plan = Plan(source.read_frame(path), source.meta_of(path))
                self._key = key
            return self._plan
