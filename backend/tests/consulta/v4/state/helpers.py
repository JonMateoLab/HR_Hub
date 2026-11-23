"""Fakes and builders for the state tests: reader-shaped mentions (the reader is merged separately), bound queries and
conversations. A mention fake has exactly the fields `PatchInput` reads, so the recognisers are tested against the
protocol, not against one implementation."""

from __future__ import annotations

from dataclasses import dataclass

from app.agents.consulta.v4.qpl import parse_turn_plan
from app.agents.consulta.v4.qpl.patch import BoundAtom
from app.agents.consulta.v4.state.model import ConversationState, ShownResult
from app.agents.consulta.v4.state.patches import PatchQuestion

CLIENT = "Master Client Level 1 Name"
VS = lambda base, form: {"base": base, "form": form}  # noqa: E731
REV = {"key": "Revenue"}
REV_PLAN_ABS = {"key": "Revenue", "vs": VS("plan", "abs")}
REV_PLAN_PCT = {"key": "Revenue", "vs": VS("plan", "pct")}
REV_LFY_ABS = {"key": "Revenue", "vs": VS("lfy", "abs")}


@dataclass(frozen=True)
class Bd:
    kind: str
    dim: str | None = None
    values: tuple = ()
    name: str | None = None
    member: str | None = None
    key: str | None = None
    variant: str | None = None


@dataclass(frozen=True)
class Rd:
    id: str
    binding: Bd


@dataclass(frozen=True)
class Mn:
    id: str
    type: str
    text: str
    candidates: tuple = ()
    default_reading: str | None = None


@dataclass(frozen=True)
class Nm:
    id: str
    value: float
    unit_hint: str | None = None


def m_client(id_, text, label):
    return Mn(id_, "client", text, (Rd("r1", Bd("filter", dim=CLIENT, values=(label,))),))


def m_dim(id_, text, dim, value, type_="dim_value"):
    return Mn(id_, type_, text, (Rd("r1", Bd("filter", dim=dim, values=(value,))),))


def m_block(id_, text, member):
    return Mn(id_, "block", text, (Rd("r1", Bd("set", name="responsable_block", member=member)),))


def m_set(id_, text, name):
    return Mn(id_, "set", text, (Rd("r1", Bd("set", name=name)),))


def m_metric(id_, text, key, variant=None):
    return Mn(id_, "metric", text, (Rd("r1", Bd("measure", key=key, variant=variant)),))


def m_axis(id_, text, dim=None, name=None):
    return Mn(id_, "axis", text, (Rd("r1", Bd("axis", dim=dim, name=name)),))


def m_filler(id_, text):
    return Mn(id_, "filler", text, (Rd("r1", Bd("filler")),))


def q(text, *mentions, numbers=()):
    return PatchQuestion(text=text, mentions=tuple(mentions), numbers=tuple(numbers))


def atom_of(m: Mn, perimeter, family, replaces=()):
    return BoundAtom(perimeter=parse_perimeter(perimeter), family=family, replaces=frozenset(replaces))


def parse_perimeter(p):
    from app.agents.consulta.v4.qpl.schema import Step

    return Step.model_validate({"id": "s1", "output": "valor", "perimeter": p}).perimeter


def filt(dim, *values):
    return {"op": "filter", "dim": dim, "values": list(values)}


def step(output="valor", **kw):
    return {"id": "s1", "output": output, **kw}


def bound(output="valor", **kw):
    """A bound (canonical-ish) `Query` with one step."""
    return parse_turn_plan({"type": "query", "steps": [step(output, **kw)]})


def ranking_by_client(perimeter=None):
    return bound(
        "ranking",
        measures=[REV, REV_PLAN_ABS],
        perimeter=perimeter or filt("Sub-CG", "LS"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV_PLAN_ABS, "dir": "asc"},
        limit=5,
    )


def shown(turn_seq, rows, dims=(CLIENT,), perimeter=None, load="L1", output="ranking", order_dir="asc"):
    return ShownResult(
        turn_seq=turn_seq,
        step="s1",
        output=output,
        group_dims=tuple(dims),
        rows=tuple((r,) if isinstance(r, str) else r for r in rows),
        perimeter=parse_perimeter(perimeter or filt("Sub-CG", "LS")),
        measures=(),
        load_id=load,
        order_dir=order_dir,
    )


def convo(*turns, load="L1") -> ConversationState:
    """A state after data turns; each turn is a bound `Query` or `(Query, [ShownResult])`."""
    st = ConversationState.new(load)
    for t in turns:
        qy, sh = t if isinstance(t, tuple) else (t, ())
        st = st.after_data(qy, shown=sh)
    return st


def state_with_ranking(rows=("A", "B", "C", "D", "E"), perimeter=None):
    """A conversation whose last answer is a ranking by client of LS, rows shown in this order."""
    first = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=perimeter or filt("Sub-CG", "LS"))
    second = ranking_by_client(perimeter)
    return convo(first, (second, [shown(2, rows, perimeter=perimeter)]))
