"""Runs the bank against the CURRENT engine, one question at a time (no parallelism: the engine shares a CLI session).

From backend/:
  PYTHONPATH=. uv run python evals/consulta/bank/run_bank.py [--smoke] [--only ID,ID] [--persona p] [--limit N]
                                                             [--resume runs/<file>.jsonl]
Writes runs/<timestamp>.jsonl ({id, question, answer_md, components, verified, plan, latency, error, meta}); `meta` =
LLM calls (total and per stage), per-stage milliseconds, skipped LLM stages, writer repair / fallback.
Resumable: with --resume FILE (or --out FILE) ids already in FILE are skipped. Multi-turn cases replay their
`history` user turns live (the engine's own answers feed the follow-up); replays are cached by prefix.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # backend/
from evals.consulta.bank.common import BANK_YAML, RUNS_DIR  # noqa: E402

# per-row pipeline meta written to the run file (round 2026-10-28): LLM-call count and per-stage times, so a slow case
# can be read as «planner retry», «writer repair» or «engine» instead of guessed from the total
META_KEYS = ("llm_calls", "llm_by_stage", "llm_ms", "stage_ms", "skipped_llm", "latency_s", "cost_usd", "writer_repaired",
             "writer_fallback", "planner_timeouts", "requests", "reasons")  # fmt: skip
SMOKE_IDS = ["CG-02", "CG-24", "TC-06", "RS-01", "MM-03", "CG-22", "CT-03", "AD-01", "AD-05", "CG-10"]


def plan_of(tool_calls: list[dict] | None) -> dict | None:
    for c in tool_calls or []:
        p = (c.get("args") or {}).get("plan") if c.get("tool") == "v2.planner" else None
        if isinstance(p, dict):
            return p
    return None


def arg(name: str) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


def main() -> None:
    import app.api.main  # noqa: F401  (must be imported first, like the API process)
    from app.consulta.runner import run_consulta

    cases = yaml.safe_load(BANK_YAML.read_text(encoding="utf-8"))["cases"]
    if "--smoke" in sys.argv:
        cases = [c for c in cases if c["id"] in SMOKE_IDS]
    if arg("--only"):
        ids = set(arg("--only").split(","))
        cases = [c for c in cases if c["id"] in ids]
    if arg("--persona"):
        cases = [c for c in cases if c["persona"] == arg("--persona")]
    if arg("--limit"):
        cases = cases[: int(arg("--limit"))]
    out = Path(arg("--resume") or arg("--out") or RUNS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.jsonl")
    done: set[str] = set()
    if out.exists():
        done = {json.loads(line)["id"] for line in out.read_text(encoding="utf-8").splitlines() if line.strip()}
    out.parent.mkdir(parents=True, exist_ok=True)
    cache: dict[tuple[str, ...], list[tuple[str, str | None, dict | None]]] = {(): []}

    def replay(turns: list[str]) -> list[tuple[str, str | None, dict | None]]:
        key = tuple(turns)
        if key in cache:
            return cache[key]
        hist = list(replay(turns[:-1]))
        try:
            r = run_consulta(turns[-1], {}, hist)
            hist.append((turns[-1], r.answer_md, plan_of(r.tool_calls)))
        except Exception as e:  # noqa: BLE001
            hist.append((turns[-1], f"(error: {e})", None))
        cache[key] = hist
        return hist

    todo = [c for c in cases if c["id"] not in done]
    print(f"{len(cases)} selected, {len(done)} already done, {len(todo)} to run -> {out}", flush=True)
    for i, c in enumerate(todo, 1):
        hist = replay(list(c.get("history") or [])) if c.get("history") else []
        t0 = time.time()
        row: dict[str, Any] = {"id": c["id"], "question": c["question"], "n_history": len(hist)}
        try:
            r = run_consulta(c["question"], {}, hist)
            row.update(answer_md=r.answer_md, components=r.components, verified=r.verified, plan=plan_of(r.tool_calls), error=None)
            row["meta"] = {k: v for k, v in (getattr(r, "meta", None) or {}).items() if k in META_KEYS}  # latency tracking
        except Exception as e:  # noqa: BLE001
            row.update(answer_md="", components=[], verified=False, plan=None, error=f"{type(e).__name__}: {e}")
        row["latency"] = round(time.time() - t0, 1)
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"[{i}/{len(todo)}] {c['id']} {row['latency']}s verified={row['verified']} err={row['error']}", flush=True)
    print(f"done -> {out}")


if __name__ == "__main__":
    main()
