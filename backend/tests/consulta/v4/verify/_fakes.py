"""Fakes that satisfy the verify/_contract Protocols (the real AnswerDoc / ExecResult are built by another part).

`Env` is a mutable scenario: a happy `valor` answer (Revenue total) that each test bends in one place.
"""

from __future__ import annotations

import dataclasses as dc
from typing import Any

from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan
from app.agents.consulta.v4.verify import VerifyInput
from app.agents.consulta.v4.verify._contract import Rendered

CAT = load_catalog()
FOOTER = "*Perímetro: todo el cierre (sin filtros) · Sep FY27 (mes)*"


@dc.dataclass
class Prov:
    load_id: str = "L1"
    request_hashes: tuple[str, ...] = ("h1",)
    term_signs: tuple[int, ...] = (1,)
    row_types: tuple[str, ...] = ("MMB",)
    n_rows: int = 10


@dc.dataclass
class Fact:
    id: str
    label: str
    metric: str
    value: float | None
    unit: str
    display: str
    formula: str = ""
    provenance: Prov = dc.field(default_factory=Prov)
    flags: tuple[str, ...] = ()

    def __post_init__(self):
        self.formula = self.formula or self.metric


@dc.dataclass
class Sentence:
    template: str = "t"
    slots: dict[str, str] = dc.field(default_factory=dict)


@dc.dataclass
class Comp:
    id: str


@dc.dataclass
class Doc:
    understood: str = "Revenue de todo el cierre · Sep FY27"
    headline: Sentence = dc.field(default_factory=Sentence)
    body: tuple[Sentence, ...] = ()
    assumptions: tuple[str, ...] = ()
    caveats: tuple[str, ...] = ()
    components: tuple[Comp, ...] = ()
    footer: str = FOOTER
    facts: tuple[Fact, ...] = ()


@dc.dataclass
class Row:
    label: str
    values: dict[str, float | None]
    flags: dict[str, str] = dc.field(default_factory=dict)


@dc.dataclass
class Excl:
    reason: str
    n: int


@dc.dataclass
class StepRes:
    id: str = "s1"
    output: str = "valor"
    facts: tuple[Fact, ...] = ()
    data: dict[str, Any] = dc.field(default_factory=dict)
    rows: tuple[Row, ...] = ()
    totals: dict[str, float | None] = dc.field(default_factory=dict)
    rows_total: int = 0
    matched_total: int | None = None
    universe_total: int | None = None
    excluded: tuple[Excl, ...] = ()
    order_key: str | None = None
    order_dir: str | None = None
    no_source_rule: str | None = None


@dc.dataclass
class Exec:
    load_id: str = "L1"
    steps: tuple[StepRes, ...] = ()


def rev_fact(value=68491.32, display="68.491,32 k$", fid="f1", label="Revenue"):
    return Fact(fid, label, "Revenue", value, "k$", display)


def step(**kw):
    return {"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}], **kw}


def query(*steps, **kw):
    return parse_turn_plan({"type": "query", "steps": list(steps) or [step()], **kw})


@dc.dataclass
class Env:
    plan: Any = dc.field(default_factory=query)
    ctx: ValidationContext = dc.field(default_factory=lambda: ValidationContext(level="bound"))
    facts: tuple[Fact, ...] = dc.field(default_factory=lambda: (rev_fact(),))
    steps: tuple[StepRes, ...] | None = None
    answer_md: str | None = None
    doc: dict[str, Any] = dc.field(default_factory=dict)
    components: dict[str, Any] = dc.field(default_factory=dict)
    load_id: str = "L1"
    patch: Any = None
    ranges: Any = None

    def input(self) -> VerifyInput:
        steps = self.steps if self.steps is not None else (StepRes(facts=self.facts),)
        md = self.answer_md
        if md is None:
            md = f"Revenue cerró **{self.facts[0].display}**.\n\n{FOOTER}"
        doc = Doc(facts=self.facts, **self.doc)
        return VerifyInput(
            plan=self.plan, ctx=self.ctx, exec=Exec(self.load_id, steps), doc=doc,
            rendered=Rendered(md, self.components), catalog=CAT, patch=self.patch, ranges=self.ranges,
        )  # fmt: skip


def codes(findings, check=None, kind="fail"):
    return [f.code for f in findings if f.kind == kind and (check is None or f.check == check)]
