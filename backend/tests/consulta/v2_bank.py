"""Shared helpers of the bank-baseline regression tests (round 2026-10-28): the verbatim failing answers
(fixtures/bank_failures.json, from the 198-case bank run) and a fake `claude` runner so the real pipeline runs
without any LLM (planner = the plan Haiku produced then, writer = the engine's own sentences).

TRACE: REQ FR-11 (TDS §7); bank baseline 2026-10-28 TRIAGE.md
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.agents.consulta.v2.pipeline import answer_v2
from app.analysis.contracts import Plan

FIX: dict[str, dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "bank_failures.json").read_text(encoding="utf-8")
)


def plan_of(case: str) -> Plan:
    return Plan.model_validate(FIX[case]["plan"])


def writer_engine(user: str) -> str:
    """A well-behaved writer: the engine's own finding sentences + every component placed."""
    hl = re.findall(r"^H\d+ \[\w+\] hechos [^|]*\| <spp_data>(.+)</spp_data>$", user, re.M)
    ids = re.findall(r"^((?:ch|kp|tb|al)_\w+) \|", user, re.M)
    return " ".join(hl) + "".join(f'\n\n```ui\n{{"id": "{i}"}}\n```' for i in ids)


class FakeCli:
    def __init__(self, plan: dict[str, Any] | None = None, writer=writer_engine):
        self.plan, self.writer, self.calls = plan, writer, []

    def __call__(self, cmd, **kw):
        sysp = cmd[cmd.index("--system-prompt") + 1]
        planner = "**Planner**" in sysp
        self.calls.append("planner" if planner else "writer")
        text = json.dumps(self.plan) if planner else self.writer(kw["input"])
        out = json.dumps({"result": text, "is_error": False, "total_cost_usd": 0.0})
        return SimpleNamespace(stdout=out, stderr="", returncode=0)


def ask(
    question: str, data, tmp_path, plan: dict[str, Any] | None = None, history=None, writer=writer_engine
):
    cli = FakeCli(plan, writer)
    res = answer_v2(
        question,
        {},
        history,
        run=cli,
        claude_bin="/bin/claude",
        data=data,
        work_dir=tmp_path,
        log_path=tmp_path / "log.jsonl",
    )
    return res, cli


def ask_case(case: str, data, tmp_path, history=None, writer=writer_engine):
    """The bank question with the plan the planner produced in the baseline run."""
    return ask(FIX[case]["question"], data, tmp_path, FIX[case]["plan"], history, writer)
