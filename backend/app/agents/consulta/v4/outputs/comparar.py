"""`comparar`: N perimeters x M measures, the difference between sides and the winner (design §5.4, §7.2, E10, C4).

Generalizes v2 `_pair` / `_comparacion`: every side is aggregated alone with the same measures (a block is a Sub-Ind
set, two blocks cannot be one group-by), so each side carries ALL the measures (VC-05). The delta between two sides is
exact arithmetic on two engine figures of the SAME unit (k$ with k$, a ratio as pp): never a ratio of ratios, never
a mix of k$ and k€. The winner follows the first measure and `winner: max|min` of the step.
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.compile.measures import ResolvedMeasure
from app.agents.consulta.v4.execute.model import Cell, StepResult
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    Labels,
    OutputContext,
    actual_fact,
    finding,
    reference_fact,
    references_of,
    understood_text,
)
from app.agents.diagnostico.engine import fmt_num
from app.engine import decompose as D

# Measures where the BIGGER side is the worse one (revenue not yet booked; its alert rule fires when it is above a
# threshold). `winner: max|min` is the bigger / smaller value; the wording «va mejor / va peor» follows the polarity.
HIGHER_IS_WORSE = frozenset({"Missing Revenues"})


def delta_fact(fb: FactBook, res: StepResult, m: ResolvedMeasure, a: Cell, b: Cell, key: str):
    """side a minus side b of one measure; n/s when either is not significant."""
    label = f"Diferencia de {m.label}"
    if not (a.usable and b.usable):
        return fb.derived(key, label, m.label, None, m.unit, res, formula="lado 1 − lado 2", display="n/s")
    assert a.value is not None and b.value is not None  # `usable` above
    d = D.difference(a.value, b.value)
    if m.unit == "ratio" and m.kind == "multiple" and m.form is None:
        return fb.derived(key, label, m.label, d, "ratio", res, formula="lado 1 − lado 2",
                          display=fmt_num(d, 2, True), unit_label="x")  # fmt: skip
    unit = "pp" if m.unit == "ratio" and m.form != "bps" else m.unit
    if m.form == "bps":
        return fb.derived(key, label, m.label, d, "ratio", res, formula="lado 1 − lado 2",
                          display=f"{fmt_num(D.to_bps(d), 2, True)} pb", unit_label="pb")  # fmt: skip
    return fb.derived(key, label, m.label, d, unit, res, signed=True, formula="lado 1 − lado 2")


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    ms = [m for m in cs.measures if m.id in cs.shown] or list(cs.measures[:1])
    sides = res.sides
    lab = [labels.add(s.text) for s in sides]
    cell = {
        (i, m.id): fb.cell(res, m, s.cells[m.id], who=s.text, sp=s.provenance, side=i)
        for i, s in enumerate(sides)
        for m in ms
    }
    m1 = ms[0]
    d1 = delta_fact(fb, res, m1, sides[0].cells[m1.id], sides[1].cells[m1.id], f"delta|{m1.id}|0|1")
    headline = Sentence(template="comparar.headline", slots={
        "lado1": lab[0], "lado2": lab[1], "medida1": m1.label,
        "F_1": cell[0, m1.id].id, "F_2": cell[1, m1.id].id, "F_delta": d1.id})  # fmt: skip
    body: list[Sentence] = []
    for m in ms:
        d = (
            d1
            if m is m1
            else delta_fact(fb, res, m, sides[0].cells[m.id], sides[1].cells[m.id], f"delta|{m.id}|0|1")
        )
        body.append(Sentence(template="comparar.measure", slots={
            "medida": m.label, "lado1": lab[0], "lado2": lab[1],
            "F_1": cell[0, m.id].id, "F_2": cell[1, m.id].id, "F_delta": d.id}))  # fmt: skip
    for i in range(2, len(sides)):
        for m in ms:
            body.append(
                Sentence(
                    template="comparar.side",
                    slots={"lado": lab[i], "medida": m.label, "F_valor": cell[i, m.id].id},
                )
            )
    for ref in references_of(ms):  # each side against its plan / last year: the VALUE next to actual and deviation (decision 2026-11-05)
        for i, sd in enumerate(sides):
            base = reference_fact(fb, res, ref.key, ref.base, sd.sums, who=sd.text, n_rows=sd.n_rows, sp=sd.provenance)
            act = cell[i, ref.level.id] if ref.level is not None else actual_fact(fb, res, ref.key, sd.sums, who=sd.text, n_rows=sd.n_rows, sp=sd.provenance)
            if base is None or act is None:
                continue
            slots = {"lado": lab[i], "F_valor": act.id, "F_base": base.id}
            if ref.abs is not None:
                slots["F_vs"] = cell[i, ref.abs.id].id
            if ref.pct is not None:
                slots["F_pct"] = cell[i, ref.pct.id].id
            kind = "abs_pct" if ref.abs is not None and ref.pct is not None else "abs" if ref.abs is not None else "pct"
            body.append(Sentence(template=f"comparar.ref.{ref.base}_{kind}", slots=slots))
    win = cs.step.sides.winner if cs.step.sides else "none"
    usable = [(i, s.cells[m1.id].value) for i, s in enumerate(sides) if s.cells[m1.id].usable]
    if win != "none" and len(usable) == len(sides):
        vals = [v for _, v in usable]
        pick = max(usable, key=lambda t: t[1]) if win == "max" else min(usable, key=lambda t: t[1])  # type: ignore[arg-type,return-value]
        if vals.count(pick[1]) == 1:
            body.append(
                Sentence(
                    template="comparar.better"
                    if (win == "max") != (m1.spec.key in HIGHER_IS_WORSE)
                    else "comparar.worse",
                    slots={"ganador": lab[pick[0]]},
                )
            )
    table = {  # sides as columns, one row per measure: the matrix the user reads
        "columns": [{"key": f"s{i + 1}", "label": sd.text} for i, sd in enumerate(sides)],
        "rows": [
            {"label": m.label, "values": {f"s{i + 1}": cell[i, m.id].id for i in range(len(sides))}}
            for m in ms
        ],
        "rows_total": len(ms),
    }
    matrix = {sd.text: {m.id: cell[i, m.id].id for m in ms} for i, sd in enumerate(sides)}  # VC-05
    pts = [{"label": s.text, "fact": cell[i, m1.id].id} for i, s in enumerate(sides) if s.cells[m1.id].usable]
    data = {
        "title": m1.label,
        "table": table,
        "matrix": matrix,
        "chart": {"unit": m1.display_unit, "series": [{"name": m1.label, "points": pts}]},
    }
    facts = fb.facts
    return OutputDoc(
        output="comparar",
        headline=headline,
        body=tuple(body),
        facts=tuple(facts),
        findings=(finding("comparison", [cell[0, m1.id], cell[1, m1.id]], "comparar", winner=win),),
        data=data,
        labels=labels.map,
        visual=VisualRequest(output="comparar", n_points=len(pts), n_groups=len(sides)),
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )
