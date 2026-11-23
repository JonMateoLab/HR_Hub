"""Caches of Consulta v3 (design §4.6): T0 exact, T1 verified plan templates, and the answer cache.

Keys (every component is a string; the key is sha256 of them joined by newline, so ANY change gives a new key):
  T0      folded question · state_digest · context_digest · catalog_version · lexicon_hash · translator_version · qpl_version
  T1      delex · signature · catalog_version · translator_version · qpl_version
  answer  plan_hash · load_id · engine_version · templates_version · catalog_version · config_version · report_identity

Values and admission:
  T0      the canonical `BoundTurn`; written only after a `verified` / `verified_with_assumption` verdict.
  T1      a `TurnPlan` with mention ids (positional in the question) plus the `slots` it was verified on. An entry is
          a CANDIDATE until TWO `verified` verdicts agree on the same relative `plan_hash` (RV-2), then ACTIVE; a library
          seed is born ACTIVE and pinned. A hit also needs the new question's slots to equal the stored ones, so a
          template is only applied to a mention table shaped like the one it was verified on.
  answer  an opaque JSON document (AnswerDoc + components + Verdict); written whenever the verdict is final.

Retirement hooks: `thumbs_down` (a 👎 retires the T0 turn and its T1 template) and the nightly audit
(`audit_sample`, `record_audit`: two consecutive cold re-translations that disagree retire an unpinned template). A
retired T1 entry stays as a tombstone so it cannot be re-admitted by two more verifications; `reinstate` is the
explicit human decision after triage.

Storage: `CacheBackend` is the whole interface (get / put / delete / keys / update); `SqliteBackend` is local
(`data/`, gitignored); a Postgres backend implements the same five methods. Nothing here reads a clock: callers pass
`now` where a timestamp is wanted, so behaviour is reproducible.

TRACE: design 18 §4.6, §10.4; ADR-0038 (D-V3-5: the cache is global per installation)
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from app.agents.consulta.v4.qpl.bind import BoundTurn
from app.agents.consulta.v4.qpl.canonical import plan_hash
from app.agents.consulta.v4.qpl.schema import QPL_VERSION, parse_turn_plan
from app.paths import DATA_DIR

TIER_T0, TIER_T1, TIER_ANSWER = "t0", "t1", "answer"
T0_VERDICTS = frozenset({"verified", "verified_with_assumption"})
T1_VERDICT = "verified"
T1_ADMISSION = 2  # verifications with the same relative plan_hash (RV-2)
T1_MIN_USERS = 2  # ... from this many distinct users (L3)
_UNRESOLVED_TAGS = frozenset({"DESCONOCIDO", "TERMINO"})  # slot tags of an unresolved span (resolve/signature.py)
AUDIT_RETIRE_AFTER = 2  # consecutive nights a cold re-translation disagrees
AUDIT_SAMPLE = 50
DEFAULT_DB = DATA_DIR / "consulta_v3_cache.sqlite"
log = logging.getLogger(__name__)


def _sha(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def digest(obj: Any) -> str:
    """Canonical digest of any JSON-able value (state, context)."""
    return _sha(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str))


def catalog_version() -> str:
    """Version of the catalog = hash of config/semantic_layer.yaml (names, formulas, sets, policies of §3.2)."""
    from app.semantic.catalog_v3 import SEMANTIC_PATH

    return hashlib.sha256(SEMANTIC_PATH.read_bytes()).hexdigest()[:16]


def state_digest(focus: BoundTurn | None, shown_rows: Sequence[str] = ()) -> str:
    """The FOCUS and the rows last shown (labels and order), not the whole state: two conversations that reach the same
    focus share cache (§4.6)."""
    return digest({"focus": focus.canonical_json() if focus else None, "rows": list(shown_rows)})


@dataclass(frozen=True)
class T0Key:
    folded: str
    state_digest: str
    context_digest: str
    catalog_version: str
    lexicon_hash: str
    translator_version: str
    qpl_version: str = QPL_VERSION

    @property
    def digest(self) -> str:
        return _sha("t0", self.folded, self.state_digest, self.context_digest, self.catalog_version,
                    self.lexicon_hash, self.translator_version, self.qpl_version)  # fmt: skip


@dataclass(frozen=True)
class T1Key:
    delex: str
    signature: str
    catalog_version: str
    translator_version: str
    qpl_version: str = QPL_VERSION

    @property
    def digest(self) -> str:
        return _sha(
            "t1", self.delex, self.signature, self.catalog_version, self.translator_version, self.qpl_version
        )


@dataclass(frozen=True)
class AnswerKey:
    plan_hash: str
    load_id: str
    engine_version: str
    templates_version: str
    # What else the verified figures and text depend on: a stale answer must not outlive a catalog edit, a saved
    # threshold change (ADR-0027) or a new reconciliation report (alerts / Cuadre read it).
    catalog_version: str = ""
    config_version: str = ""
    report_identity: str = ""

    @property
    def digest(self) -> str:
        return _sha("answer", self.plan_hash, self.load_id, self.engine_version, self.templates_version,
                    self.catalog_version, self.config_version, self.report_identity)  # fmt: skip


# ---------------------------------------------------------------- storage
class CacheBackend(Protocol):
    """The whole storage interface. Values are JSON-able dicts."""

    def get(self, tier: str, key: str) -> dict | None: ...
    def put(self, tier: str, key: str, value: dict) -> None: ...
    def delete(self, tier: str, key: str) -> bool: ...
    def keys(self, tier: str) -> list[str]: ...  # sorted
    def update(
        self, tier: str, key: str, fn: Callable[[dict | None], dict | None]
    ) -> dict | None: ...  # atomic


class MemoryBackend:
    def __init__(self) -> None:
        self._d: dict[tuple[str, str], str] = {}
        self._lock = threading.RLock()

    def get(self, tier, key):
        with self._lock:
            v = self._d.get((tier, key))
            return json.loads(v) if v is not None else None

    def put(self, tier, key, value):
        with self._lock:
            self._d[(tier, key)] = json.dumps(value, sort_keys=True, ensure_ascii=False)

    def delete(self, tier, key):
        with self._lock:
            return self._d.pop((tier, key), None) is not None

    def keys(self, tier):
        with self._lock:
            return sorted(k for t, k in self._d if t == tier)

    def update(self, tier, key, fn):
        with self._lock:
            new = fn(self.get(tier, key))
            if new is None:
                self.delete(tier, key)
            else:
                self.put(tier, key, new)
            return new


class SqliteBackend:
    """One table `cache(tier, key, value)`. A connection per call (safe across threads); `:memory:` keeps one."""

    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._shared = (
            sqlite3.connect(":memory:", check_same_thread=False) if self.path == ":memory:" else None
        )
        self._lock = threading.RLock()
        with self._conn() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS cache (tier TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (tier, key))"
            )

    def _conn(self) -> sqlite3.Connection:
        return self._shared or sqlite3.connect(self.path, timeout=10)

    def _run(self, sql: str, args: tuple = ()):
        with self._lock:
            c = self._conn()
            try:
                with c:
                    return c.execute(sql, args).fetchall()
            finally:
                if c is not self._shared:
                    c.close()

    def get(self, tier, key):
        rows = self._run("SELECT value FROM cache WHERE tier=? AND key=?", (tier, key))
        return json.loads(rows[0][0]) if rows else None

    def put(self, tier, key, value):
        self._run(
            "INSERT OR REPLACE INTO cache(tier,key,value) VALUES (?,?,?)",
            (tier, key, json.dumps(value, sort_keys=True, ensure_ascii=False)),
        )

    def delete(self, tier, key):
        with self._lock:
            c = self._conn()
            try:
                with c:
                    return c.execute("DELETE FROM cache WHERE tier=? AND key=?", (tier, key)).rowcount > 0
            finally:
                if c is not self._shared:
                    c.close()

    def keys(self, tier):
        return [r[0] for r in self._run("SELECT key FROM cache WHERE tier=? ORDER BY key", (tier,))]

    def update(self, tier, key, fn):
        with self._lock:
            new = fn(self.get(tier, key))
            if new is None:
                self.delete(tier, key)
            else:
                self.put(tier, key, new)
            return new


# ---------------------------------------------------------------- the three caches
@dataclass
class T1Hit:
    plan: dict  # TurnPlan JSON with mention ids
    relative_hash: str
    pinned: bool


class CacheStore:
    """The three caches over a backend. A backend or entry fault NEVER propagates: it is logged with its traceback,
    counted (`stats[<tier>_error]`), reported to the caller through `take_errors()` (the pipeline writes
    `trace.cache[tier] = "error"`, distinct from a miss) and the operation degrades to a miss / no-op. A cache is an
    optimisation: an already verified answer must reach the user when its write fails."""

    def __init__(self, backend: CacheBackend | None = None):
        self.stats: dict[str, int] = {}
        self._tl = threading.local()
        if backend is not None:
            self.backend: CacheBackend = backend
        else:
            try:
                self.backend = SqliteBackend()
            except (sqlite3.Error, OSError):
                log.warning("consulta v3 cache: sqlite unavailable, using an in-memory cache", exc_info=True)
                self.backend = MemoryBackend()
                self._note_error(TIER_T0)

    def _count(self, name: str) -> None:
        self.stats[name] = self.stats.get(name, 0) + 1

    def _note_error(self, tier: str) -> None:
        self._count(f"{tier}_error")
        errs = getattr(self._tl, "errs", None)
        if errs is None:
            errs = self._tl.errs = set()
        errs.add(tier)

    def take_errors(self) -> set[str]:
        """Tiers that faulted on this thread since the last call (and forget them)."""
        errs = getattr(self._tl, "errs", None) or set()
        self._tl.errs = set()
        return set(errs)

    def _safe(self, tier: str, what: str, fn: Callable[[], Any], default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - a cache fault is never a user-visible failure
            log.warning("consulta v3 cache: %s %s failed", tier, what, exc_info=True)
            self._note_error(tier)
            return default

    def _read(self, tier: str, key: str) -> dict | None:
        return self._safe(tier, "read", lambda: self.backend.get(tier, key))

    def _drop_corrupt(self, tier: str, key: str, why: str) -> None:
        log.warning("consulta v3 cache: corrupt %s entry %s (%s): deleted", tier, key[:12], why)
        self._note_error(tier)
        self._safe(tier, "delete", lambda: self.backend.delete(tier, key))

    # ---- T0
    def get_t0(self, key: T0Key) -> BoundTurn | None:
        v = self._read(TIER_T0, key.digest)
        if v:
            try:
                turn = BoundTurn.model_validate(v["turn"])
            except Exception:  # noqa: BLE001 - an entry of an older shape is corrupt for this code: delete it
                self._drop_corrupt(TIER_T0, key.digest, "does not validate")
                self._count("t0_miss")
                return None
            self._count("t0_hit")
            return turn
        self._count("t0_miss")
        return None

    def put_t0(self, key: T0Key, turn: BoundTurn, verdict: str) -> bool:
        """Only a verified verdict is cached; anything else is ignored (returns False)."""
        if verdict not in T0_VERDICTS:
            return False
        doc = {"turn": json.loads(turn.model_dump_json()), "plan_hash": turn.plan_hash, "verdict": verdict}
        return self._safe(TIER_T0, "write", lambda: self.backend.put(TIER_T0, key.digest, doc) or True, False)

    # ---- T1
    def get_t1(self, key: T1Key, slots: Sequence[tuple[str, str]]) -> T1Hit | None:
        v = self._read(TIER_T1, key.digest)
        try:
            if not v or v["status"] != "active" or [list(s) for s in slots] != v["slots"]:
                self._count("t1_miss")
                return None
            hit = T1Hit(v["plan"], v["relative_hash"], v["pinned"])
        except (KeyError, TypeError):
            self._drop_corrupt(TIER_T1, key.digest, "missing fields")
            self._count("t1_miss")
            return None
        self._count("t1_hit")
        return hit

    def seed_t1(self, key: T1Key, slots: Sequence[tuple[str, str]], plan: dict) -> None:
        """A library seed: active at once and pinned (design §4.6, «o semilla de la biblioteca (fijado)»)."""
        rel = plan_hash(parse_turn_plan(plan))
        doc = _t1(plan, rel, slots, "active", rel_count=T1_ADMISSION, pinned=True)
        self._safe(TIER_T1, "seed", lambda: self.backend.put(TIER_T1, key.digest, doc))

    def observe_t1(
        self, key: T1Key, slots: Sequence[tuple[str, str]], plan: dict, verdict: str,
        user: str | None = None, *, blocked: bool = False,
    ) -> str:
        """One verdict on a plan the translator produced. Returns the entry status after it:
        none | candidate | active | retired (a tombstone is never re-admitted by verdicts).

        L3: a GLOBAL template needs T1_ADMISSION verifications from at least T1_MIN_USERS DISTINCT users (hashes are
        stored, never ids): one user repeating a question cannot seed everyone's cache. A question with an unresolved
        span (`DESCONOCIDO` / `TERMINO` slot) or a caller-flagged long unknown span (`blocked`) is never counted."""
        if verdict != T1_VERDICT:
            return (self._read(TIER_T1, key.digest) or {}).get("status", "none")
        if blocked or any(tag in _UNRESOLVED_TAGS for _, tag in slots):
            return (self._read(TIER_T1, key.digest) or {}).get("status", "none")
        rel = plan_hash(parse_turn_plan(plan))
        uh = hashlib.sha256(f"t1-user\x00{user or ''}".encode()).hexdigest()[:16]  # no user = one anonymous bucket
        out: dict[str, str] = {}

        def upd(cur: dict | None) -> dict | None:
            if cur is not None and cur["status"] in ("retired", "active"):
                out["s"] = cur["status"]
                return cur
            if cur is not None and cur["relative_hash"] == rel and cur["slots"] == [list(s) for s in slots]:
                n = cur["verifications"] + 1
                users = sorted({*cur.get("users", []), uh})
            else:  # first sight, or a different plan / shape: start counting again
                n, users = 1, [uh]
            status = "active" if n >= T1_ADMISSION and len(users) >= T1_MIN_USERS else "candidate"
            out["s"] = status
            return {**_t1(plan, rel, slots, status, rel_count=n, pinned=False), "users": users}

        if self._safe(
            TIER_T1, "observe", lambda: self.backend.update(TIER_T1, key.digest, upd) or True, False
        ):
            return out.get("s", "none")
        return "none"

    def retire_t1(self, key: T1Key | str, reason: str) -> bool:
        k = key if isinstance(key, str) else key.digest
        found: dict[str, bool] = {}

        def upd(cur: dict | None) -> dict | None:
            if cur is None:
                return None
            found["x"] = True
            return {**cur, "status": "retired", "retired_reason": reason}

        self._safe(TIER_T1, "retire", lambda: self.backend.update(TIER_T1, k, upd))
        return found.get("x", False)

    def reinstate_t1(self, key: T1Key | str) -> bool:
        """Human decision after triage: drop the tombstone so the template can be learned again from zero."""
        return self.backend.delete(TIER_T1, key if isinstance(key, str) else key.digest)

    def t1_entry(self, key: T1Key | str) -> dict | None:
        return self.backend.get(TIER_T1, key if isinstance(key, str) else key.digest)

    # ---- retirement hooks
    def thumbs_down(
        self, t0: T0Key | None = None, t1: T1Key | None = None, reason: str = "thumbs_down"
    ) -> None:
        """A 👎 on a turn: the exact entry goes, and so does the template it came from (pinned or not)."""
        if t0 is not None:
            self._safe(TIER_T0, "delete", lambda: self.backend.delete(TIER_T0, t0.digest))
        if t1 is not None:
            self.retire_t1(t1, reason)

    def audit_sample(self, day: date, n: int = AUDIT_SAMPLE) -> list[str]:
        """Tonight's slice of active, unpinned templates: every one is visited within 7 nights (§10.4)."""
        out = []
        for k in self.backend.keys(TIER_T1):
            if int(k[:8], 16) % 7 != day.toordinal() % 7:
                continue
            v = self.backend.get(TIER_T1, k)
            if v and v["status"] == "active" and not v["pinned"]:
                out.append(k)
        return out[:n]

    def record_audit(self, key: str, cold_relative_hash: str) -> str:
        """Result of a cold re-translation: `agree` | `discrepancy` | `retired` (two nights in a row)."""
        out: dict[str, str] = {}

        def upd(cur: dict | None) -> dict | None:
            if cur is None or cur["status"] != "active":
                out["r"] = "agree"
                return cur
            if cold_relative_hash == cur["relative_hash"]:
                out["r"] = "agree"
                return {**cur, "audit_misses": 0}
            misses = cur.get("audit_misses", 0) + 1
            if misses >= AUDIT_RETIRE_AFTER and not cur["pinned"]:
                out["r"] = "retired"
                return {**cur, "audit_misses": misses, "status": "retired", "retired_reason": "audit"}
            out["r"] = "discrepancy"
            return {**cur, "audit_misses": misses}

        self.backend.update(TIER_T1, key, upd)
        return out["r"]

    # ---- answers
    def get_answer(self, key: AnswerKey) -> dict | None:
        v = self._read(TIER_ANSWER, key.digest)
        self._count("answer_hit" if v else "answer_miss")
        return v

    def put_answer(self, key: AnswerKey, doc: dict) -> None:
        self._safe(TIER_ANSWER, "write", lambda: self.backend.put(TIER_ANSWER, key.digest, doc))

    def delete_answer(self, key: AnswerKey) -> None:
        """A stored answer that cannot be rebuilt is removed so it is not tried (and failed) on every turn."""
        self._safe(TIER_ANSWER, "delete", lambda: self.backend.delete(TIER_ANSWER, key.digest))


def _t1(
    plan: dict, rel: str, slots: Sequence[tuple[str, str]], status: str, *, rel_count: int, pinned: bool
) -> dict:
    return {
        "plan": plan, "relative_hash": rel, "slots": [list(s) for s in slots], "status": status,
        "verifications": rel_count, "pinned": pinned, "audit_misses": 0,
    }  # fmt: skip
