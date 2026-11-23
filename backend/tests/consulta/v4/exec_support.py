"""Shared helpers of the compile / execute / outputs tests (not fixtures: each sub-package wires its own).

`synthetic_repo()` is the small invented Book1 of `tests.api.conftest` (Sub-CG Top Client / LS / I&S / 0, two clients
each, one Missing Revenues row) behind a ParquetRepository, built once per process. `run()` is the whole walking
skeleton minus the LLM and the bind step: bound-plan JSON -> compile -> execute.
"""

from __future__ import annotations

import json
import pathlib
import tempfile
from functools import lru_cache
from typing import Any

from app.agents.consulta.v4.compile import compile_query
from app.agents.consulta.v4.execute.executor import Executor
from app.agents.consulta.v4.outputs import OutputContext, build_output
from app.agents.consulta.v4.qpl import load_catalog, parse_turn_plan

CLIENT = "Master Client Level 1 Name"
VS = lambda base, form: {"base": base, "form": form}  # noqa: E731


@lru_cache(maxsize=1)
def synthetic_repo():
    from app.ingest.pipeline import build_load
    from app.repo.parquet import ParquetRepository
    from tests.api.conftest import synthetic_book1_rows
    from tests.synthetic import make_raw_book1

    load = build_load(make_raw_book1(synthetic_book1_rows()), "ab" * 32, "synthetic.xlsx")
    repo = ParquetRepository(pathlib.Path(tempfile.mkdtemp(prefix="v3syn")))
    repo.save_load(load)
    return repo


def flt(dim: str, *values) -> dict:
    return {"op": "filter", "dim": dim, "values": list(values)}


def query(*steps: dict, show: list[str] | None = None) -> dict:
    return {"type": "query", "steps": list(steps), **({"show": show} if show else {})}


def step(sid: str = "s1", output: str = "valor", **kw: Any) -> dict:
    return {"id": sid, "output": output, **kw}


def run(repo, plan: dict | str, **exec_kw: Any):
    cat = load_catalog()
    q = parse_turn_plan(plan if isinstance(plan, str) else json.dumps(plan))
    ep = compile_query(q, cat)
    res = Executor(repo, cat, **exec_kw).run(ep)
    return ep, res


def answer(repo, plan: dict, sid: str | None = None, **exec_kw: Any):
    """plan -> OutputDoc of the shown step (or `sid`)."""
    ep, res = run(repo, plan, **exec_kw)
    sr = res.result(sid or res.shown[-1])
    return build_output(sr, OutputContext(load_catalog(), res, "Sep FY27")), res
