"""End-to-end harness: the real `V3Engine` over a load, a `ReplayTranslator` with recorded plans and an in-memory cache.

`ask` records the plan under the key the engine will compute (same normalise / resolve / delexicalise, same state shape),
so a test reads like a conversation: question, the plan the LLM would emit, the answer. No model is ever called.
"""

from __future__ import annotations

from typing import Any

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.pipeline import STATE_CONTEXT_KEY, V3Engine
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.state.model import ConversationState, shown_step
from app.agents.consulta.v4.translate.backends import ReplayTranslator, replay_key

CLIENT = "Master Client Level 1 Name"
VS = lambda base, form: {"base": base, "form": form}  # noqa: E731
REV = {"key": "Revenue"}
REV_PLAN_ABS = {"key": "Revenue", "vs": VS("plan", "abs")}
REV_PLAN_PCT = {"key": "Revenue", "vs": VS("plan", "pct")}


def make_engine(data: Any, plans: dict | None = None, store: CacheStore | None = None) -> V3Engine:
    return V3Engine(data, ReplayTranslator(plans), store or CacheStore(MemoryBackend()), None)


def data_access(real_tools) -> EngineDataAccess:
    return EngineDataAccess(real_tools)


def record(eng: V3Engine, question: str, plan: dict | None, state: dict | None = None) -> None:
    if plan is None:
        return
    lex = eng.lexicon()
    st = ConversationState.from_json(state)
    shape = state_shape(
        shown_step(st.focus.query).output if st and st.focus else None,
        [a.name for a in shown_step(st.focus.query).group_by] if st and st.focus else (),
    )
    d = delexicalise(resolve(normalize(question, lex), lex), shape)
    eng.translator.record(replay_key(d.delex, d.signature), plan)  # type: ignore[attr-defined]


def ask(eng: V3Engine, question: str, plan: dict | None = None, state: dict | None = None, **ctx: Any):
    record(eng, question, plan, state)
    context = dict(ctx)
    if state is not None:
        context[STATE_CONTEXT_KEY] = state
    return eng.answer(question, context)


def q1(*steps: dict, show: list[str] | None = None) -> dict:
    return {"type": "query", "steps": list(steps), **({"show": show} if show else {})}


def s(output: str = "valor", sid: str = "s1", **kw: Any) -> dict:
    return {"id": sid, "output": output, **kw}


def mention(i: str, reading: str | None = None) -> dict:
    return {"op": "mention", "id": i, **({"reading": reading} if reading else {})}
