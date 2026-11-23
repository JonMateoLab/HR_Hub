"""Hold-out stream 2 helpers: run the REAL resolver + validator on a question and a plan (no LLM, no data access)."""

from __future__ import annotations

import dataclasses
from typing import Any

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.policy import rules as PR
from app.agents.consulta.v4.qpl.bind import validation_context
from app.agents.consulta.v4.qpl.schema import Query, parse_turn_plan
from app.agents.consulta.v4.qpl.validate import validate
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import data_access, make_engine


def qv_codes(tools, question: str, plan: dict[str, Any]) -> list[tuple[str, str]]:
    """(code, path) of the first failing validator rule, with the policy's ignorable mentions applied like the pipeline."""
    eng = make_engine(data_access(tools))
    lex = eng.lexicon()
    table = resolve(normalize(question, lex), lex)
    try:
        parsed = parse_turn_plan(plan)
    except Exception:  # noqa: BLE001 - QV-01 is validate()'s to report
        parsed = None
    ctx = validation_context(table, load_id=lex.load_id)
    if isinstance(parsed, Query):
        ctx = dataclasses.replace(ctx, ignored=ctx.ignored | PR.ignorable_mentions(parsed, table, eng.cat))
    return [(e.code, e.path) for e in validate(plan, eng.cat, ctx)]
