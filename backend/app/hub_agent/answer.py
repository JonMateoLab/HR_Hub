"""The answer envelope: Facts in, the shape the portal already renders out (ADR-0059, etapa 1).

There is no model here. The prose of etapa 1 is a template: it states what was read and lists the figures, and
every number in it comes out of `Fact.display`. That is not a placeholder for the model's prose -- it is the
mechanism the model will have to use in etapa 2. The writer will emit `{f1}`, `{f2}` and this module will put the
figures in, which is what makes "the model never computes" a property of the code rather than a promise.

`fill` is that substitution, and it is strict on purpose: a hole with no fact is an error, and prose that already
contains a digit is refused outright.
"""

from __future__ import annotations

import re
from typing import Any

from app.cargable.kit import result
from app.hub_agent.execute import Outcome
from app.hub_agent.facts import as_dict
from app.hub_agent.plan import Plan
from app.hub_agent.sources import block, markdown

HOLE = re.compile(r"\{(f\d+)\}")
DIGIT = re.compile(r"\d")


class WroteANumber(ValueError):
    """The writer put a digit in its prose. The answer is not published (design §3.1 step 4)."""


def fill(prose: str, out: Outcome) -> str:
    """Put the figures into a text of holes. A digit written by the writer is refused, not cleaned up."""
    without = HOLE.sub("", prose)
    if DIGIT.search(without):
        raise WroteANumber("the prose carries a digit that is not a fact: " + without[:120])
    facts = out.values

    def one(m: re.Match[str]) -> str:
        fid = m.group(1)
        if fid not in facts:
            raise WroteANumber(f"the prose cites {fid}, which is not a fact of this turn")
        return facts[fid].display

    return HOLE.sub(one, prose)


def _understood(plan: Plan) -> str:
    bits = []
    for step in plan.steps:
        where = ", ".join(f"{k}={v}" for k, v in sorted(step.filters.items())) or "no filter"
        by = f", by {step.breakdown}" if step.breakdown else ""
        period = f", {step.period}" if step.period else ""
        bits.append(f"{step.area} ({', '.join(step.metrics)}; {where}{by}{period})")
    cross = f"; crossed on {plan.cross.on}" if plan.cross else ""
    return f"{plan.intent} of " + " and ".join(bits) + cross


def prose(plan: Plan, out: Outcome) -> str:
    """The deterministic text of etapa 1: one line per figure, each one a Fact. No model has seen this."""
    if not out.facts:
        return "No figure came back for this question. What the requests answered is under «Limits»."
    lines = []
    for step in plan.steps:
        facts = out.by_step(step.id)
        if not facts:
            continue
        lines.append(f"**{step.area}**")
        for f in facts:
            head = f"{f.label} — " if f.label else ""
            mark = " (apportioned)" if f.estimated else ""
            mark += " (below the minimum base: not compared)" if f.below_materiality else ""
            lines.append(f"- {head}{f.metric}: {f.display}{mark}")
        lines.append("")
    return "\n".join(lines).strip()


def envelope(plan: Plan, out: Outcome, md: str | None = None) -> dict[str, Any]:
    """The answer the API serves: the portal's own envelope, plus the facts and the sources block.

    `md` is the prose when something else wrote it (etapa 2's writer, already filled). Left out, the deterministic
    text of etapa 1 is used.
    """
    body = md if md is not None else prose(plan, out)
    env = result(
        md=body + "\n\n" + markdown(out),
        understood=_understood(plan),
        components=[],
        tools=[
            {"area": c.area, "query": c.query, "path": c.path, "params": c.params, "status": c.status}
            for c in out.calls
        ],
        steps=[],
        outcome="verified" if out.facts else "no_data",
    )
    env["turn_id"] = "hub"
    env["verified"] = bool(out.facts)
    env["facts"] = [as_dict(f) for f in out.facts]
    env["declared"] = block(out)
    env["plan"] = plan.model_dump(mode="json")
    return env


def refusal(words: str, reason: str) -> dict[str, Any]:
    """What the agent answers when the contract says no: the crosswalk's own words, and why, with no figures."""
    env = result(md=words, understood=reason, components=[], tools=[], steps=[], outcome="refused")
    env["turn_id"] = "hub"
    env["verified"] = False
    env["facts"] = []
    env["declared"] = {"sources": [], "limits": [{"kind": "refusal", "area": "", "text": reason}], "facts": 0}
    env["plan"] = None
    return env
