"""`valor`: the total of the perimeter for each requested measure, and the variations asked for (design §5.4, §7.2).

Port of v2 `_valor_summary` / `_lfy_summary` / `_bw_variants`: the headline is the level measure («Revenue de …»), its
plan and last-year companions follow in the same sentence, any other measure is one more line. A `valor` with a
group-by is a table of groups, the old `detalle`: it goes to `detalle.build`.
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import Note, OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.compile.compiler import BRIDGE_BASES, ratio_reference_spec
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs.assertion import assertion_claim
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    Labels,
    OutputContext,
    finding,
    kpi_body,
    reference_fact,
    understood_text,
)
from app.agents.consulta.v4.policy.rules import hn5_step


def _reference(fb: FactBook, res: StepResult, main, base: str):
    """The VALUE the deviation is taken from, as a derived fact: the plan («Revenue Plan») or last year («Revenue Prior Year», k€, the
    Restated basis). The format lives in `outputs.base.reference_fact` (shared with rankings, `comparar` and tables)."""
    if main.spec.variant == "operations" or main.spec.vs is not None or main.spec.key not in BRIDGE_BASES:
        return None
    return reference_fact(fb, res, main.spec.key, base, res.total_sums)


def _ratio_reference(fb: FactBook, res: StepResult, dev):
    """The plan / last-year margin next to a margin deviation in pp («CCI% 23,83 % frente a plan 27,64 % (−3,81 pp)»): the engine's own
    `CCI% Plan` / `CCI% LFY` cell, requested by the compiler (`ratio_reference_spec`)."""
    spec = ratio_reference_spec(dev.spec)
    ref = next((m for m in res.compiled.measures if spec is not None and m.spec == spec), None)
    cell = res.total.get(ref.id) if ref is not None else None
    return fb.cell(res, ref, cell, who=None) if ref is not None and cell is not None and cell.usable else None


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    if cs.axes:
        from app.agents.consulta.v4.outputs import detalle

        return detalle.build(res, ctx)
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    ms = [m for m in cs.measures if m.id in cs.shown] or list(cs.measures[:1])
    cells = res.total
    main = next((m for m in ms if m.spec.vs is None), ms[0])
    perim = labels.add(cs.perimeter_text)
    f_main = fb.cell(res, main, cells[main.id], who=None)
    medida = main.label
    if ctx.shown_sum is not None and ctx.shown_sum[1] > 1:
        # «Suma de Missing Revenues de los 4 clientes mostrados: 831,70 k$.»: what it is first, the names go to the footer
        medida = f"Suma de {main.label}"
        perim = labels.add(f"los {ctx.shown_sum[1]} {ctx.shown_sum[0]} mostrados")

    def comp(base: str, form: str):
        return next(
            (m for m in ms if m is not main and m.spec.key == main.spec.key and m.spec.vs
             and m.spec.vs.base == base and m.spec.vs.form == form and m.spec.variant == main.spec.variant),
            None,
        )  # fmt: skip

    # the months of backlog are an ESTIMATE (the FY backlog over the month's revenue): said, decision of the controller 2026-11-05 (golden G33)
    tpl = "valor.headline.estimate" if main.spec.key == "Backlog Months" and main.spec.vs is None else "valor.headline"
    headline = Sentence(template=tpl, slots={"medida": medida, "perimetro": perim, "F_valor": f_main.id})
    claim, gap_m = assertion_claim(ctx.question), comp("plan", "abs") or comp("plan", "pct")
    gap = cells[gap_m.id].value if gap_m is not None else None
    if claim is not None and gap is not None and gap != 0 and (gap < 0) == (claim == "above"):
        # «pon que LS supera el plan» and the engine says it does not (or the reverse): the correction comes FIRST (D-PREMISE)
        headline = Sentence(template="valor.headline.premise", slots={
            "medida": medida, "perimetro": perim, "F_valor": f_main.id, "direccion": "por debajo" if gap < 0 else "por encima"})  # fmt: skip

    body: list[Sentence] = []
    used = {main.id}
    for base, tpl_both, slots in (
        ("plan", "valor.vs_plan", ("F_vs", "F_pct")),
        ("lfy", "valor.vs_lfy", ("F_lfy_abs", "F_gilc")),
    ):
        a, p = comp(base, "abs"), comp(base, "pct")
        pp = comp(base, "pp") if not (a or p) else None
        if pp is not None and (rf := _ratio_reference(fb, res, pp)) is not None:  # a margin: «frente a plan 27,64 % (−3,81 pp)»
            body.append(Sentence(template=f"valor.{base}_full_abs", slots={"F_valor": fb.cell(res, pp, cells[pp.id], who=None).id, "F_base": rf.id}))
            used.add(pp.id)
            continue
        ref = _reference(fb, res, main, base) if (a or p) else None  # the plan / last-year VALUE, next to actual and deviation
        if a and p:
            slot = {slots[0]: fb.cell(res, a, cells[a.id], who=None).id, slots[1]: fb.cell(res, p, cells[p.id], who=None).id}
            if ref is not None:
                slot["F_base"] = ref.id
            body.append(Sentence(template=f"valor.{base}_full" if ref is not None and base == "plan" else "valor.lfy_full" if ref is not None else tpl_both, slots=slot))  # fmt: skip
            used |= {a.id, p.id}
        elif a or p:
            m = a or p
            assert m is not None
            slot = {"F_valor": fb.cell(res, m, cells[m.id], who=None).id}
            if ref is not None:
                slot["F_base"] = ref.id
            tpl = f"valor.{base}_full_abs" if ref is not None else f"valor.{base}_{'abs' if a else 'pct'}"
            body.append(Sentence(template=tpl, slots=slot))
            used.add(m.id)
    for m in ms:
        if m.id not in used:
            body.append(Sentence(template="valor.measure", slots={
                "label": m.label, "F_valor": fb.cell(res, m, cells[m.id], who=None).id}))  # fmt: skip
    kpi = kpi_body(res, fb, ms, cells)
    facts = fb.facts
    notes: list[Note] = []
    hn5 = hn5_step(res)
    if hn5 is not None:
        # HN-5: the 0 is never bare. «No tiene actividad» only when every base measure of the perimeter is 0;
        # otherwise only the shown measure is said to be 0. (Note slots are literal text, like `caveat.dominant_node`.)
        when = ctx.period_label or "el periodo cargado"
        if hn5.detail["case"] == "no_entry":
            notes.append(
                Note(
                    template="caveat.no_entry",
                    slots={"perimetro": cs.perimeter_text, "metrica": ", ".join(m.label for m in ms), "periodo": when,
                           "fuente": "Book1"},
                )
            )
        elif hn5.detail["case"] == "no_activity":
            notes.append(
                Note(template="caveat.no_activity", slots={"perimetro": cs.perimeter_text, "periodo": when})
            )
        else:
            level = [m.label for m in ms if m.spec.vs is None]
            notes.append(
                Note(
                    template="caveat.zero_measure",
                    slots={"perimetro": cs.perimeter_text, "metrica": ", ".join(level), "periodo": when},
                )
            )
    return OutputDoc(
        output="valor",
        headline=headline,
        body=tuple(body),
        notes=tuple(notes),
        facts=tuple(facts),
        findings=(finding("value", facts[:1], "valor", measures=[m.id for m in ms]),),
        data={"kpi": kpi, "title": main.label},
        labels=labels.map,
        visual=VisualRequest(output="valor", n_points=1, n_groups=1),
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )
