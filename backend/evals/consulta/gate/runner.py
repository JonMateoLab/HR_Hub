"""Runs an evaluation set against an engine, one turn at a time, resumable.

An engine is any callable `(question, context, history) -> result` where `result` has `answer_md`, `verified` and,
optionally, `meta`, `components`, `tool_calls`, `error` (what `app.consulta.runner.run_consulta` returns for v2 and what
`answer_v3` is expected to return). The gate never imports an engine at module load: `load_engine` does it on demand,
so grading, comparing and dry-runs work without the app.

Records go to `<label>/runs/<set>/run<k>.jsonl`, one line per turn, appended and flushed per turn, so an interrupted
run resumes where it stopped.

H4: a gate run is COLD. `load_engine("v3")` forces `SPP_CONSULTA_V3_CACHE=off`, builds the engine on a throwaway, empty cache
database per run and writes its traces to `<label>/traces.jsonl`; after each turn the runner reads the turn's trace and records
whether any cache level served it (`rec["cache"]`). A served turn invalidates the run (manifest + gate precondition).
INFRA is for transport faults only (CLI missing, network); any other engine exception or a timeout is an engine failure that
stays in the denominator (DS-REVIEW F2, F9).
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import signal
import tempfile
import threading
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents.consulta.v4.trace import hash_obj, hash_text
from evals.consulta.gate.common import is_transport_fault
from evals.consulta.gate.sets import EvalSet, TurnSpec, Unit

PLANNER_ENV = "SPP_CONSULTA_PLANNER_MODEL"
V3_MODEL_ENV = "SPP_CONSULTA_V3_MODEL"  # the translator (v3, now v4) reads this one, not PLANNER_ENV
V3_MODEL_ENGINES = ("v3", "v4", "shadow")  # v3 was renamed v4: a gate run says v4 (ISSUE-091); keep v3 for old runs


def model_env(engine: str, model: str | None) -> dict[str, str]:
    """The env vars that make `--planner-model` reach the engine under test. v3/v4 (and shadow, which runs both) read
    V3_MODEL_ENV: before this, a «v4 haiku» run was a Sonnet run under another label (ISSUE-091)."""
    if not model:
        return {}
    env = {PLANNER_ENV: model}
    if engine in V3_MODEL_ENGINES:
        env[V3_MODEL_ENV] = model
    return env


def effective_models(environ: Any) -> dict[str, str]:
    """What each engine will actually use (defaults included), for the manifest. `v4_translator` is the same variable
    as `v3_translator` (kept so old manifests still compare)."""
    translator = environ.get(V3_MODEL_ENV) or "sonnet"
    return {
        "v2_planner": environ.get(PLANNER_ENV) or "default",
        "v3_translator": translator,
        "v4_translator": translator,
    }


# pipeline meta worth keeping per turn (same keys as the bank runner, plus what v3 reports)
META_KEYS = (
    "llm_calls", "llm_by_stage", "llm_ms", "stage_ms", "skipped_llm", "latency_s", "cost_usd", "writer_repaired",
    "writer_fallback", "planner_timeouts", "requests", "reasons", "non_answer", "outcome", "plan_hash", "path", "t",
    "trace_id", "llm_models", "bug", "error_type", "plan_json", "prompt_version", "hidden_answer_md", "cache", "v4",
)  # fmt: skip
CACHE_ENV = "SPP_CONSULTA_V3_CACHE"
CACHE_PATHS = ("cache_t0", "cache_t1")  # trace.path values that mean a cached plan answered
ENGINE_ALIASES = {"v2": "v2", "v3": "app.agents.consulta.v4.pipeline:answer_v3"}

log = logging.getLogger(__name__)

Engine = Callable[[str, dict[str, Any], list[tuple[Any, ...]]], Any]


class EngineTimeout(Exception):
    pass


class V3GateEngine:
    """The v3 engine as a gate run needs it: cache OFF, a fresh empty cache database per run, traces next to the label.

    `begin_run(k)` swaps the store for a new empty one, so run 2 cannot be served by anything run 1 learned (DS F2). The engine
    is installed with `set_engine` and called through `answer_v3`, exactly the product entry point.
    """

    def __init__(self, label_dir: Path | None, translator: Any = None):
        self.label_dir = label_dir
        self.translator = translator
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self.stores: list[str] = []

    def begin_run(self, run: int) -> None:
        from app.agents.consulta.v2.adapter import default_data_access
        from app.agents.consulta.v4 import pipeline
        from app.agents.consulta.v4.cache.store import CacheStore
        from app.agents.consulta.v4.trace import TraceWriter

        os.environ[CACHE_ENV] = "off"
        if self._tmp is not None:
            self._tmp.cleanup()
        self._tmp = tempfile.TemporaryDirectory(prefix=f"gate-cold-cache-run{run}-")
        db = Path(self._tmp.name) / "cache.sqlite"
        self.stores.append(str(db))
        writer = TraceWriter(self.label_dir / "traces.jsonl") if self.label_dir else None
        pipeline.set_engine(
            pipeline.V3Engine(
                default_data_access(), translator=self.translator, store=CacheStore(db), trace_writer=writer
            )
        )

    def __call__(self, question: str, context: dict[str, Any], history: list[tuple[Any, ...]]) -> Any:
        from app.agents.consulta.v4 import pipeline

        return pipeline.answer_v3(question, context, history)


class V4GateEngine(V3GateEngine):
    """v4 as the gate needs it: the same cold, per-run v3 engine, through `runner.run_v4` (the product path). v4 is ONE
    merged engine on the v3 core (ADR-0041 amended 2026-11-03): v2 is not called, so there is no `meta.v4.alt`."""

    def __call__(self, question: str, context: dict[str, Any], history: list[tuple[Any, ...]]) -> Any:
        from app.consulta.runner import run_v4

        return run_v4(question, context, history)


def load_engine(spec: str, label_dir: Path | None = None) -> Engine:
    """`v2` (the donor engine via `_run_v1_v2`), `v3` (cold `answer_v3`), `stub:decline` / `stub:echo` (negative controls)
    or `package.module:callable`."""
    if spec.startswith("stub:"):
        from evals.consulta.gate import stubs

        return stubs.load(spec)
    spec = ENGINE_ALIASES.get(spec, spec)
    if spec == "v2" or spec == ENGINE_ALIASES["v3"]:
        import app.api.main  # noqa: F401  (same bootstrap as the API process; the runners of qset2/qset3 do it too)

    if spec == "v2":
        from app.consulta.runner import _run_v1_v2

        def run_v2(question: str, context: dict[str, Any], history: list[Any]) -> Any:
            return _run_v1_v2(question, context, history, "v2")  # donor engine, called directly (ADR-0041)

        return run_v2
    if spec == ENGINE_ALIASES["v3"]:
        os.environ[CACHE_ENV] = "off"
        return V3GateEngine(label_dir)
    if spec == "v4":
        import app.api.main  # noqa: F401  (same bootstrap as the API process)

        os.environ[CACHE_ENV] = "off"
        return V4GateEngine(label_dir)
    mod, _, attr = spec.partition(":")
    if not attr:
        raise ValueError(
            f"engine {spec!r}: expected 'v2', 'v3', 'stub:decline|echo' or 'package.module:callable'"
        )
    return getattr(importlib.import_module(mod), attr)


class TraceTail:
    """Reads `<label>/traces.jsonl` incrementally and answers `cache evidence of trace_id` for the turn just run."""

    def __init__(self, path: Path):
        self.path = path
        self.offset = path.stat().st_size if path.exists() else 0  # lines of earlier invocations are not ours
        self.seen: dict[str, dict[str, Any]] = {}

    def poll(self) -> None:
        if not self.path.exists():
            return
        with self.path.open("rb") as f:
            f.seek(self.offset)
            chunk = f.read()
        last_nl = chunk.rfind(b"\n")
        if last_nl < 0:
            return
        self.offset += last_nl + 1
        for ln in chunk[: last_nl + 1].decode("utf-8", "replace").splitlines():
            try:
                d = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if d.get("trace_id"):
                self.seen[d["trace_id"]] = d

    def evidence(self, trace_id: str | None) -> dict[str, Any] | None:
        if not trace_id:
            return None
        self.poll()
        d = self.seen.get(trace_id)
        if d is None:
            return None
        models = sorted({c.get("model") for c in d.get("llm_calls") or [] if c.get("model")})
        return {
            "path": d.get("path"), "levels": d.get("cache") or {}, "versions": d.get("versions") or {},
            "load_id": d.get("load_id"), "models": models,
            "resolved_models": sorted({c.get("resolved_model") for c in d.get("llm_calls") or [] if c.get("resolved_model")}),
            "n_llm_calls": len(d.get("llm_calls") or []),
        }  # fmt: skip


def cache_evidence(rec: dict[str, Any], tail: TraceTail | None) -> dict[str, Any]:
    """Did any cache level serve this turn? `served` is True / False, or None when there is no evidence (v2, no trace)."""
    meta = rec.get("meta") or {}
    ev = (tail.evidence(meta.get("trace_id")) if tail else None) or {}
    path = ev.get("path") or meta.get("path")
    levels = ev.get("levels") or {}
    served: bool | None
    if path in CACHE_PATHS or any(v == "hit" for v in levels.values()):
        served = True
    elif levels or ev:
        served = False  # the trace states every level: none hit
    else:
        served = None if path is None else False  # only `path` known: an answer-cache hit would be invisible
    return {
        "path": path,
        "levels": levels,
        "served": served,
        **{k: v for k, v in ev.items() if k in ("versions", "load_id", "models", "resolved_models")},
    }


def plan_of(result: Any) -> dict[str, Any] | None:
    """The plan the engine used: `meta.plan`, else the args of the `v2.planner` tool call (as POST /ask does)."""
    meta = getattr(result, "meta", None) or {}
    for key in ("plan", "plan_json"):
        if isinstance(meta.get(key), dict):
            return meta[key]
    for c in getattr(result, "tool_calls", None) or []:
        if c.get("tool") in ("v2.planner", "v3.plan") and isinstance((c.get("args") or {}).get("plan"), dict):
            return c["args"]["plan"]
    return None


def to_record(result: Any) -> dict[str, Any]:
    """Normalises an engine result into the turn record every grader and the aggregator read."""
    meta = {k: v for k, v in (getattr(result, "meta", None) or {}).items() if k in META_KEYS}
    plan = plan_of(result)
    comps = getattr(result, "components", None) or []
    answer = getattr(result, "answer_md", None)
    # the graders (grade_qset2: `chart_ok`) read these counts; a record without them fails every chart turn (F1)
    charts = getattr(result, "charts", None)
    charts_n = (
        len(charts) if charts else sum(1 for c in comps if isinstance(c, dict) and c.get("type") == "chart")
    )
    return {
        "answer_md": answer,
        "verified": bool(getattr(result, "verified", False)),
        "components": comps,
        "charts_n": charts_n,
        "components_n": len(comps),
        "tool_calls_n": len(getattr(result, "tool_calls", None) or []),
        "meta": meta,
        "plan": plan,
        "plan_hash": meta.get("plan_hash") or (hash_obj(plan) if plan else None),
        "answer_hash": hash_text((answer or "") + json.dumps(comps, sort_keys=True, default=str)),
        "outcome": meta.get("outcome"),
        "cost_usd": meta.get("cost_usd"),
        "error": getattr(result, "error", None),
        "infra": is_transport_fault(getattr(result, "error", None)),
        # v3 only: the conversation state the turn ended in; the runner hands it to the next turn (design 18 §6.5)
        "state_json": (getattr(result, "meta", None) or {}).get("state_json"),
    }


def call_engine(
    engine: Engine,
    question: str,
    history: list[tuple[Any, ...]],
    timeout: int = 300,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One engine call -> a record (never raises). INFRA only for a transport fault; an engine exception or a timeout is a FAIL."""
    # SIGALRM is POSIX-only: on Windows there is no hard timeout (the engine's own CLI timeout still applies)
    use_alarm = timeout > 0 and hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()
    if use_alarm:
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(EngineTimeout()))
        signal.alarm(timeout)
    t0 = time.time()
    try:
        rec = to_record(engine(question, dict(context or {}), list(history)))
    except EngineTimeout:
        rec = _infra_record("timeout")
    except Exception as e:  # noqa: BLE001  recorded (not swallowed): INFRA if it is a transport fault, else an engine failure
        msg = f"{type(e).__name__}: {e}"[:300]
        log.warning("engine raised on a gate turn: %s", msg, exc_info=True)
        rec = _infra_record(msg)
        rec["tb"] = traceback.format_exc()[-600:]
    finally:
        if use_alarm:
            signal.alarm(0)
    rec["latency_s"] = round(time.time() - t0, 2)
    return rec


def _infra_record(error: str) -> dict[str, Any]:
    """A record for a turn with no answer. `infra` is True ONLY for transport faults; the rest is an engine failure."""
    return {
        "answer_md": None, "verified": False, "components": [], "charts_n": 0, "components_n": 0,
        "tool_calls_n": 0, "meta": {}, "plan": None, "plan_hash": None,
        "answer_hash": None, "outcome": None, "cost_usd": None, "error": error, "infra": is_transport_fault(error),
    }  # fmt: skip


def run_path(label_dir: Path, set_name: str, run: int) -> Path:
    return label_dir / "runs" / set_name / f"run{run}.jsonl"


def load_records(path: Path) -> dict[tuple[str, int], dict[str, Any]]:
    """Last line wins per (id, turn), so a retried INFRA turn replaces the failed one."""
    out: dict[tuple[str, int], dict[str, Any]] = {}
    if not path.exists():
        return out
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:  # half-written last line after a crash
                continue
            out[(r["id"], int(r["turn"]))] = r
    return out


def select_units(units: list[Unit], ids: set[str] | None = None, limit: int = 0) -> list[Unit]:
    if ids:
        units = [u for u in units if u.uid in ids or any(t.id in ids for t in u.turns)]
    return units[:limit] if limit else units


def pending(
    eval_set: EvalSet, units: list[Unit], label_dir: Path, runs: int, retry_infra: bool = False
) -> dict[int, list[TurnSpec]]:
    """Turns still to run per run number (for --dry-run and for the resume logic)."""
    out: dict[int, list[TurnSpec]] = {}
    for run in range(1, runs + 1):
        done = load_records(run_path(label_dir, eval_set.name, run))
        todo = []
        for u in units:
            for t in u.turns:
                prev = done.get((t.id, t.turn))
                if prev is None or (retry_infra and prev.get("infra")):
                    todo.append(t)
        out[run] = todo
    return out


def run_set(
    eval_set: EvalSet,
    engine: Engine,
    label_dir: Path,
    runs: int = 1,
    ids: set[str] | None = None,
    limit: int = 0,
    retry_infra: bool = False,
    timeout: int = 300,
    sleep: float = 0.0,
    log: Callable[[str], None] = print,
    stats: dict[str, Any] | None = None,
) -> int:
    """Runs the set `runs` times; returns the number of turns actually executed (0 when everything was already done).

    `stats` (optional) collects `cache_served` (turn-runs served by a cache: the run is then NOT cold) and `no_evidence`."""
    units = select_units(eval_set.units(), ids, limit)
    n_exec = 0
    stats = stats if stats is not None else {}
    tail = TraceTail(label_dir / "traces.jsonl") if hasattr(engine, "begin_run") else None
    for run in range(1, runs + 1):
        begin = getattr(engine, "begin_run", None)
        if (
            begin is not None
            and any(  # a fresh empty cache per run, only when this run still has turns to execute
                (t.id, t.turn) not in load_records(run_path(label_dir, eval_set.name, run))
                for u in units
                for t in u.turns
            )
        ):
            begin(run)
        path = run_path(label_dir, eval_set.name, run)
        path.parent.mkdir(parents=True, exist_ok=True)
        done = load_records(path)
        for u in units:
            history: list[tuple[Any, ...]] = list(u.static_history)
            v3_state: dict[str, Any] | None = None
            for t in u.turns:
                prev = done.get((t.id, t.turn))
                if prev is not None and not (retry_infra and prev.get("infra")):
                    history.append((t.question, prev.get("answer_md"), prev.get("plan")))
                    v3_state = prev.get("state_json") or v3_state
                    continue
                ctx = {"_v3_state": v3_state} if v3_state else {}
                rec = call_engine(engine, t.question, history, timeout, ctx)
                rec["cache"] = cache_evidence(rec, tail)
                if rec["cache"]["served"]:
                    stats["cache_served"] = stats.get("cache_served", 0) + 1
                elif rec["cache"]["served"] is None and not rec.get("error"):
                    stats["no_evidence"] = stats.get("no_evidence", 0) + 1
                rec.update(id=t.id, turn=t.turn, run=run, ts=datetime.now(UTC).isoformat(timespec="seconds"))
                if not eval_set.sealed:
                    rec["question"] = (
                        t.question
                    )  # sealed sets keep the text only in the set file, not in our output
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                done[(t.id, t.turn)] = rec
                history.append((t.question, rec.get("answer_md"), rec.get("plan")))
                v3_state = rec.get("state_json") or v3_state
                n_exec += 1
                state = (
                    f"INFRA {str(rec['error'])[:50]}"
                    if rec["infra"]
                    else ("ok" if rec["verified"] else "unverified")
                )
                log(f"[{eval_set.name} run{run}] {t.id}#{t.turn} {rec['latency_s']}s {state}")
                if sleep:
                    time.sleep(sleep)
    return n_exec
